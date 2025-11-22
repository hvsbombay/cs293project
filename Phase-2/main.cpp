#include <json.hpp>
#include "Graph.hpp"
#include "KShortestPaths.hpp"
#include "ApproxShortestPath.hpp"
#include <iostream>
#include <fstream>
#include <chrono>
#include <vector>

using json = nlohmann::json;
using namespace std;

// Global graph instance
Graph graph;
ApproxShortestPath* approx_sp = nullptr;
// Global toggle to control whether KShortestPaths heuristic counts the candidate itself
// in the overlap penalty. This can be set from the queries JSON `meta` section
// using the key `ksp_count_self_in_overlap_penalty` (boolean).
bool g_count_self_in_overlap_penalty = false;

// Load graph from JSON
void loadGraph(const string& filename) {
    ifstream file(filename);
    if (!file.is_open()) {
        cerr << "Failed to open graph file: " << filename << endl;
        exit(1);
    }
    
    json graph_json;
    file >> graph_json;
    
    // Load nodes
    if (graph_json.contains("nodes")) {
        for (const auto& node_json : graph_json["nodes"]) {
            Node node;
            node.id = node_json["id"];
            node.lat = node_json["lat"];
            node.lon = node_json["lon"];
            
            if (node_json.contains("pois")) {
                for (const auto& poi : node_json["pois"]) {
                    node.pois.push_back(poi);
                }
            }
            
            graph.addNode(node);
        }
    }
    
    // Load edges
    if (graph_json.contains("edges")) {
        for (const auto& edge_json : graph_json["edges"]) {
            Edge edge;
            edge.id = edge_json["id"];
            edge.u = edge_json["u"];
            edge.v = edge_json["v"];
            edge.length = edge_json["length"];
            edge.average_time = edge_json["average_time"];
            edge.oneway = edge_json.value("oneway", false);
            edge.road_type = edge_json.value("road_type", "local");
            edge.deleted = false;
            
            graph.addEdge(edge);
        }
    }
    
    graph.finalize();
    
    cerr << "Loaded graph: " << graph.getNodeCount() << " nodes, " 
         << graph.getEdgeCount() << " edges" << endl;
    
    // Initialize approximate shortest path structures
    approx_sp = new ApproxShortestPath(graph);
    cerr << "Initializing landmarks for approximate shortest paths..." << endl;
    auto start_init = chrono::high_resolution_clock::now();
    approx_sp->initialize();
    auto end_init = chrono::high_resolution_clock::now();
    double init_duration = chrono::duration<double, milli>(end_init - start_init).count();
    cerr << "Initialization complete! Time: " << init_duration << " ms" << endl;
}

// Process a single query (Phase 2 implementation) with try-catch
json process_query(const json& query) {
    json result;
    
    try {
        string query_type = query["type"];
        
        if (query_type == "remove_edge") {
            int edge_id = query["edge_id"];
            auto id = query["id"];
            bool success = graph.removeEdge(edge_id);
            result["id"] = id;
            result["done"] = success;
        }
        else if (query_type == "modify_edge") {
            int edge_id = query["edge_id"];
            auto id = query["id"];
            Edge patch;
            bool has_patch = false;
            
            if (query.contains("patch") && !query["patch"].empty()) {
                has_patch = true;
                const auto& patch_json = query["patch"];
                
                if (patch_json.contains("length")) {
                    patch.length = patch_json["length"];
                }
                if (patch_json.contains("average_time")) {
                    patch.average_time = patch_json["average_time"];
                }
                if (patch_json.contains("speed_profile")) {
                    for (const auto& speed : patch_json["speed_profile"]) {
                        patch.speed_profile.push_back(speed);
                    }
                }
                if (patch_json.contains("road_type")) {
                    patch.road_type = patch_json["road_type"];
                }
            }
            
            bool success = graph.modifyEdge(edge_id, patch, has_patch);
            result["id"] = id;
            result["done"] = success;
        }
        else if (query_type == "k_shortest_paths") {
            auto id = query["id"];
            int source = query["source"];
            int target = query["target"];
            int k = query["k"];
            string mode = query["mode"];
            
            KShortestPaths ksp(graph);
            vector<PathInfo> paths = ksp.findKShortestPaths(source, target, k, mode);
            
            result["id"] = id;
            json paths_json = json::array();
            
            for (const auto& path_info : paths) {
                json path_obj;
                path_obj["path"] = path_info.path;
                path_obj["length"] = path_info.length;
                paths_json.push_back(path_obj);
            }
            
            result["paths"] = paths_json;
        }
        else if (query_type == "k_shortest_paths_heuristic") {
            auto id = query["id"];
            int source = query["source"];
            int target = query["target"];
            int k = query["k"];
            double overlap_threshold = query["overlap_threshold"]; // percentage
            
            KShortestPaths ksp(graph);
            vector<PathInfo> paths = ksp.findKShortestPathsHeuristic(source, target, k, overlap_threshold, g_count_self_in_overlap_penalty);
            
            result["id"] = id;
            json paths_json = json::array();
            
            for (const auto& path_info : paths) {
                json path_obj;
                path_obj["path"] = path_info.path;
                path_obj["length"] = path_info.length;
                paths_json.push_back(path_obj);
            }
            
            result["paths"] = paths_json;
        }
        else if (query_type == "approx_shortest_path") {
            auto id = query["id"];
            double time_budget_ms = query["time_budget_ms"];
            double acceptable_error_pct = query["acceptable_error_pct"];
            
            // Process queries one by one as per new specification
            vector<pair<int, int>> queries_list;
            for (const auto& q : query["queries"]) {
                int source = q["source"];
                int target = q["target"];
                queries_list.push_back({source, target});
            }
            
            // Process individually with time budget check
            json distances_json = json::array();
            auto query_start = chrono::high_resolution_clock::now();
            
            for (const auto& [source, target] : queries_list) {
                auto now = chrono::high_resolution_clock::now();
                double elapsed = chrono::duration<double, milli>(now - query_start).count();
                
                // Check if we've exceeded the time budget
                if (elapsed >= time_budget_ms) {
                    // Reject remaining queries - don't process them
                    json dist_obj;
                    dist_obj["source"] = source;
                    dist_obj["target"] = target;
                    dist_obj["approx_shortest_distance"] = -1.0; // Indicate failure/timeout
                    dist_obj["status"] = "timeout"; // Explicit status
                    distances_json.push_back(dist_obj);
                    continue;
                }
                
                double remaining_time = time_budget_ms - elapsed;
                double approx_dist = approx_sp->findApproxPath(source, target, remaining_time, acceptable_error_pct);
                
                json dist_obj;
                dist_obj["source"] = source;
                dist_obj["target"] = target;
                dist_obj["approx_shortest_distance"] = approx_dist;
                distances_json.push_back(dist_obj);
            }
            
            result["id"] = id;
            result["distances"] = distances_json;
        }
        else {
            result["error"] = "Unknown query type: " + query_type;
        }
        
    } catch (const exception& e) {
        // Gracefully handle errors as per new specification
        result["error"] = string("Exception: ") + e.what();
        if (query.contains("id")) {
            result["id"] = query["id"];
        }
    } catch (...) {
        // Catch any other exceptions
        result["error"] = "Unknown exception occurred";
        if (query.contains("id")) {
            result["id"] = query["id"];
        }
    }
    
    return result;
}

int main(int argc, char* argv[]) {
    if (argc != 4 && argc != 3) {
        cerr << "Usage: " << argv[0] << " <graph.json> <queries.json> [output.json]" << endl;
        return 1;
    }
    
    // Load graph
    loadGraph(argv[1]);
    
    // Read queries from second file
    ifstream queries_file(argv[2]);
    if (!queries_file.is_open()) {
        cerr << "Failed to open " << argv[2] << endl;
        return 1;
    }
    json queries_json;
    queries_file >> queries_json;
    
    // Extract meta and events as per new specification
    json meta;
    json events;
    
    if (queries_json.contains("meta")) {
        meta = queries_json["meta"];
        // Read optional KSP heuristic toggle from meta
        if (meta.contains("ksp_count_self_in_overlap_penalty")) {
            try {
                g_count_self_in_overlap_penalty = meta["ksp_count_self_in_overlap_penalty"].get<bool>();
            } catch (...) {
                // Ignore parse errors and keep default
            }
        }
    }
    
    if (queries_json.contains("events")) {
        events = queries_json["events"];
    } else if (queries_json.is_array()) {
        // Fallback for old format
        events = queries_json;
    } else {
        cerr << "Invalid query format - missing 'events' field" << endl;
        return 1;
    }
    
    vector<json> results;
    
    // Process each query one by one with try-catch
    for (const auto& query : events) {
        auto start_time = chrono::high_resolution_clock::now();
        
        json result = process_query(query);
        
        auto end_time = chrono::high_resolution_clock::now();
        result["processing_time"] = chrono::duration<double, milli>(end_time - start_time).count();
        results.push_back(result);
    }
    
    // Write output with new format: {meta: {...}, results: [...]}
    json output;
    if (!meta.is_null()) {
        output["meta"] = meta;
    }
    output["results"] = results;

    if (argc == 4) {
        ofstream output_file(argv[3]);
        if (!output_file.is_open()) {
            cerr << "Failed to open output.json for writing" << endl;
            return 1;
        }
        output_file << output.dump(4) << endl;
        output_file.close();
    } else {
        cout << output.dump(4) << endl;
    }
    
    // Cleanup
    if (approx_sp) {
        delete approx_sp;
    }
    
    return 0;
}
