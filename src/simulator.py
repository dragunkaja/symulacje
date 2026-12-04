"""Simulate individual rides with one time-ordered event queue."""

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from enum import IntEnum
import heapq
from itertools import count

from model_alpha import Trip, chosen_edge, edge_length, find_route


class Event(IntEnum):
    DEPARTURE = 0
    EDGE_ENTRY = 1
    SENSOR_CROSSING = 2
    EDGE_EXIT = 3
    ARRIVAL = 4


@dataclass
class Cyclist:
    id: int
    trip: Trip
    route: list[tuple]
    current_edge: tuple | None = None
    state: str = "waiting"
    arrival_time: float | None = None
    edge_entries: list[tuple] = field(default_factory=list)
    edge_exits: list[tuple] = field(default_factory=list)


@dataclass
class SimulationResult:
    cyclists: list[Cyclist]
    edge_counts: Counter
    sensor_counts: Counter
    started_in_window: int

    @property
    def travel_times(self):
        return [rider.arrival_time - rider.trip.start_second for rider in self.cyclists
                if rider.arrival_time is not None]


def simulate(graph, trips, sensors, strategy, *, window=(0, 3600), preference=1.0):
    """Count crossings in [start, end) and finish every scheduled ride."""
    start, end = window
    if start >= end:
        raise ValueError("The measurement window must have positive duration.")

    sensors_by_edge = defaultdict(list)
    sensor_counts = Counter({sensor.sensor_id: 0 for sensor in sensors})
    for sensor in sensors:
        sensors_by_edge[sensor.edge].append(sensor)

    cyclists = []
    queue = []
    serial = count()

    def schedule(time, event, rider_id, segment=0, sensor_id=None):
        heapq.heappush(queue, (time, event, next(serial), rider_id, segment, sensor_id))

    for rider_id, trip in enumerate(trips):
        nodes = find_route(graph, trip.origin, trip.destination, strategy, preference=preference)
        route = []
        for u, v in zip(nodes, nodes[1:]):
            key, attrs = chosen_edge(graph, u, v, strategy, preference=preference)
            route.append(((u, v, key), edge_length(attrs)))
        cyclists.append(Cyclist(rider_id, trip, route))
        schedule(trip.start_second, Event.DEPARTURE, rider_id)

    edge_counts = Counter()
    started_in_window = 0
    while queue:
        time, event, _, rider_id, segment, sensor_id = heapq.heappop(queue)
        rider = cyclists[rider_id]
        if event == Event.DEPARTURE:
            rider.state = "riding"
            started_in_window += start <= time < end
            schedule(time, Event.EDGE_ENTRY if rider.route else Event.ARRIVAL, rider_id)
        elif event == Event.EDGE_ENTRY:
            edge, length = rider.route[segment]
            rider.current_edge = edge
            rider.edge_entries.append((edge, time))
            duration = length / (rider.trip.speed_kmh / 3.6)
            # Retain the edge-midpoint convention for edge totals only.
            if start <= time + duration / 2 < end:
                edge_counts[edge] += 1
            for sensor in sensors_by_edge[tuple(map(str, edge))]:
                schedule(time + sensor.fraction * duration, Event.SENSOR_CROSSING,
                         rider_id, sensor_id=sensor.sensor_id)
            schedule(time + duration, Event.EDGE_EXIT, rider_id, segment)
        elif event == Event.SENSOR_CROSSING:
            if start <= time < end:
                sensor_counts[sensor_id] += 1
        elif event == Event.EDGE_EXIT:
            rider.edge_exits.append((rider.current_edge, time))
            rider.current_edge = None
            if segment + 1 < len(rider.route):
                schedule(time, Event.EDGE_ENTRY, rider_id, segment + 1)
            else:
                schedule(time, Event.ARRIVAL, rider_id)
        else:
            rider.state = "arrived"
            rider.arrival_time = time

    return SimulationResult(cyclists, edge_counts, sensor_counts, started_in_window)
