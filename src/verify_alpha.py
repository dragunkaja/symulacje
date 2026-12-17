"""Verify recorded movements against the directed graph and timing rules."""

from collections import Counter
from math import isclose

import networkx as nx

from model_alpha import bicycle_allowed, edge_cost, edge_length


def verify(graph, trips, sensors, result, strategy, preference, window):
    start, end = window
    expected_edges = Counter()
    expected_sensors = Counter({sensor.sensor_id: 0 for sensor in sensors})
    checked_segments = 0

    # Precompute reference costs and use single-source Dijkstra from each origin.
    reference = nx.DiGraph()
    reference.add_nodes_from(graph)
    for u, v, attrs in graph.edges(data=True):
        if bicycle_allowed(attrs):
            cost = edge_cost(attrs, strategy, preference=preference)
            if not reference.has_edge(u, v) or cost < reference[u][v]["weight"]:
                reference.add_edge(u, v, weight=cost)
    distances = {}

    for trip, rider in zip(trips, result.cyclists, strict=True):
        def check(condition, rule):
            if not condition:
                raise ValueError(f"{strategy}, agent {rider.id}: {rule}")

        check(rider.trip == trip, "niezgodne dane podróży")
        check(rider.state == "arrived" and rider.current_edge is None, "brak zakończenia")
        check([edge for edge, _ in rider.edge_entries] == [edge for edge, _ in rider.route],
              "przebieg różni się od zaplanowanej trasy")
        node, time = trip.origin, trip.start_second
        route_cost = 0.0
        for entry, exit in zip(rider.edge_entries, rider.edge_exits, strict=True):
            edge, entered = entry
            exited_edge, exited = exit
            u, v, key = edge
            check(u == node and graph.has_edge(u, v, key) and exited_edge == edge,
                  "niespójna lub niedozwolona krawędź skierowana")
            attrs = graph.edges[edge]
            check(bicycle_allowed(attrs), "zakaz ruchu rowerów")
            duration = edge_length(attrs) / (trip.speed_kmh / 3.6)
            check(isclose(entered, time, abs_tol=1e-8) and
                  isclose(exited, entered + duration, abs_tol=1e-8), "błędny czas odcinka")
            if start <= entered + duration / 2 < end:
                expected_edges[edge] += 1
            for sensor in sensors:
                if sensor.edge == (str(u), str(v), str(key)):
                    if start <= entered + sensor.fraction * duration < end:
                        expected_sensors[sensor.sensor_id] += 1
            route_cost += edge_cost(attrs, strategy, preference=preference)
            node, time = v, exited
            checked_segments += 1

        check(node == trip.destination and rider.arrival_time is not None
              and isclose(rider.arrival_time, time, abs_tol=1e-8), "błędny cel lub czas dotarcia")
        if trip.origin not in distances:
            distances[trip.origin] = nx.single_source_dijkstra_path_length(reference, trip.origin)
        check(isclose(route_cost, distances[trip.origin][trip.destination], abs_tol=1e-8),
              "koszt trasy przekracza minimum")

    if (result.started_in_window != sum(start <= trip.start_second < end for trip in trips)
            or result.edge_counts != expected_edges or result.sensor_counts != expected_sensors):
        raise ValueError(f"{strategy}: niezgodne sumy startów lub przejazdów")
    return {"status": "passed", "checked_rides": len(trips), "checked_segments": checked_segments}
