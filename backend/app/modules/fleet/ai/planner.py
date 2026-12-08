"""Route planner (Module 6 AI): vehicle routing with time windows and capacities.

Given a depot, the vehicles available and the day's stops (each with coordinates, an
optional arrival window, minutes needed on site and a load in kg), the planner assigns
stops to vehicles and orders them so that every window and every vehicle's capacity is
respected and total driving time is as low as possible. Stops that cannot fit are listed,
not silently dropped.

Solver: Google OR-Tools routing (a constraint-programming search), first solution by
"path cheapest arc", then improved with guided local search until the time limit.
Driving times come from the M6 ETA model at the hour the routes start.

Baseline: what a dispatcher does by hand, "first come, first served". Stops are taken in
order of their window, and each goes to whichever vehicle can get there soonest.

Times inside the planner are whole minutes after the plan's start time.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from ortools.constraint_solver import pywrapcp, routing_enums_pb2

from app.modules.fleet.ai.geo import haversine_km

HORIZON = 24 * 60
MAX_WAIT = 4 * 60
DROP_PENALTY = 1_000_000


@dataclass
class PlanStop:
    key: str
    lat: float
    lng: float
    window_start: int | None = None  # minutes after the plan start
    window_end: int | None = None
    service_minutes: int = 15
    load_kg: int = 0


@dataclass
class PlanVehicle:
    key: str
    capacity_kg: int | None = None


@dataclass
class RouteStop:
    key: str
    arrival: int  # minutes after plan start
    wait: int
    late_by: int = 0


@dataclass
class Route:
    vehicle: str
    stops: list[RouteStop] = field(default_factory=list)
    drive_minutes: int = 0
    end_minutes: int = 0  # back at the depot (or at the last stop if not returning)
    load_kg: int = 0


@dataclass
class Plan:
    routes: list[Route]
    unassigned: list[str]
    drive_minutes: int
    late_stops: int
    method: str

    @property
    def on_time_stops(self) -> int:
        return sum(1 for r in self.routes for s in r.stops if s.late_by == 0)


TravelFn = Callable[[list[float]], list[float]]


def travel_matrix(depot: tuple[float, float], stops: list[PlanStop], minutes_for_km: TravelFn) -> list[list[int]]:
    """Driving minutes between every pair of points; index 0 is the depot."""
    points = [depot] + [(s.lat, s.lng) for s in stops]
    kms = [haversine_km(*a, *b) for a in points for b in points]
    minutes = minutes_for_km(kms)
    n = len(points)
    return [[0 if i == j else max(1, round(minutes[i * n + j])) for j in range(n)] for i in range(n)]


def _service(stops: list[PlanStop], node: int) -> int:
    return 0 if node == 0 else stops[node - 1].service_minutes


def solve(
    depot: tuple[float, float], vehicles: list[PlanVehicle], stops: list[PlanStop], minutes_for_km: TravelFn,
    return_to_depot: bool = True, time_limit_s: float = 3.0,
) -> Plan:
    """Best routes found by OR-Tools within the time limit."""
    if not stops or not vehicles:
        return Plan([Route(v.key) for v in vehicles], [s.key for s in stops], 0, 0, "or-tools")
    matrix = travel_matrix(depot, stops, minutes_for_km)
    n = len(matrix)
    if not return_to_depot:  # driving back costs nothing when the van stays at the last venue
        for i in range(n):
            matrix[i][0] = 0

    manager = pywrapcp.RoutingIndexManager(n, len(vehicles), 0)
    routing = pywrapcp.RoutingModel(manager)

    def drive(i: int, j: int) -> int:
        return matrix[manager.IndexToNode(i)][manager.IndexToNode(j)]

    def drive_and_service(i: int, j: int) -> int:
        a = manager.IndexToNode(i)
        return _service(stops, a) + matrix[a][manager.IndexToNode(j)]

    drive_cb = routing.RegisterTransitCallback(drive)
    time_cb = routing.RegisterTransitCallback(drive_and_service)
    routing.SetArcCostEvaluatorOfAllVehicles(drive_cb)
    routing.AddDimension(time_cb, MAX_WAIT, HORIZON, True, "time")
    time_dim = routing.GetDimensionOrDie("time")

    for node, stop in enumerate(stops, start=1):
        index = manager.NodeToIndex(node)
        start = stop.window_start if stop.window_start is not None else 0
        end = stop.window_end if stop.window_end is not None else HORIZON
        time_dim.CumulVar(index).SetRange(max(0, start), max(max(0, start), end))
        routing.AddDisjunction([index], DROP_PENALTY)

    if any(v.capacity_kg for v in vehicles) and any(s.load_kg for s in stops):
        loads = [0] + [s.load_kg for s in stops]
        load_cb = routing.RegisterUnaryTransitCallback(lambda i: loads[manager.IndexToNode(i)])
        caps = [v.capacity_kg or 10**9 for v in vehicles]
        routing.AddDimensionWithVehicleCapacity(load_cb, 0, caps, True, "load")

    for v in range(len(vehicles)):
        routing.AddVariableMinimizedByFinalizer(time_dim.CumulVar(routing.End(v)))

    params = pywrapcp.DefaultRoutingSearchParameters()
    params.first_solution_strategy = routing_enums_pb2.FirstSolutionStrategy.PATH_CHEAPEST_ARC
    params.local_search_metaheuristic = routing_enums_pb2.LocalSearchMetaheuristic.GUIDED_LOCAL_SEARCH
    params.time_limit.FromMilliseconds(int(time_limit_s * 1000))
    solution = routing.SolveWithParameters(params)
    if solution is None:
        return Plan([Route(v.key) for v in vehicles], [s.key for s in stops], 0, 0, "or-tools")

    routes, assigned = [], set()
    for v, vehicle in enumerate(vehicles):
        route = Route(vehicle.key)
        index = routing.Start(v)
        prev_ready = 0  # when the vehicle could leave the previous node
        while not routing.IsEnd(index):
            nxt = solution.Value(routing.NextVar(index))
            a, b = manager.IndexToNode(index), manager.IndexToNode(nxt)
            route.drive_minutes += matrix[a][b]
            if b != 0:
                arrival = solution.Value(time_dim.CumulVar(nxt))
                route.stops.append(RouteStop(stops[b - 1].key, arrival, max(0, arrival - (prev_ready + matrix[a][b]))))
                route.load_kg += stops[b - 1].load_kg
                assigned.add(b)
                prev_ready = arrival + _service(stops, b)
            index = nxt
        route.end_minutes = solution.Value(time_dim.CumulVar(index)) if route.stops else 0
        routes.append(route)
    unassigned = [s.key for i, s in enumerate(stops, start=1) if i not in assigned]
    return Plan(routes, unassigned, sum(r.drive_minutes for r in routes), 0, "or-tools")


def first_come_baseline(
    depot: tuple[float, float], vehicles: list[PlanVehicle], stops: list[PlanStop], minutes_for_km: TravelFn,
    return_to_depot: bool = True,
) -> Plan:
    """Stops in order of their window; each to the vehicle that can reach it soonest."""
    matrix = travel_matrix(depot, stops, minutes_for_km)
    order = sorted(range(1, len(stops) + 1), key=lambda i: (stops[i - 1].window_start or 0, i))
    routes = [Route(v.key) for v in vehicles]
    at = [0] * len(vehicles)  # node each vehicle is at
    free = [0] * len(vehicles)  # when it can leave
    load = [0] * len(vehicles)
    unassigned, late = [], 0
    for node in order:
        stop = stops[node - 1]
        options = [v for v, veh in enumerate(vehicles) if not veh.capacity_kg or load[v] + stop.load_kg <= veh.capacity_kg]
        if not options:
            unassigned.append(stop.key)
            continue
        v = min(options, key=lambda k: free[k] + matrix[at[k]][node])
        reach = free[v] + matrix[at[v]][node]
        arrival = max(reach, stop.window_start or 0)
        late_by = max(0, arrival - stop.window_end) if stop.window_end is not None else 0
        late += late_by > 0
        routes[v].stops.append(RouteStop(stop.key, arrival, arrival - reach, late_by))
        routes[v].drive_minutes += matrix[at[v]][node]
        routes[v].load_kg += stop.load_kg
        load[v] += stop.load_kg
        free[v], at[v] = arrival + stop.service_minutes, node
    for v, route in enumerate(routes):
        if route.stops and return_to_depot:
            route.drive_minutes += matrix[at[v]][0]
        route.end_minutes = free[v] + (matrix[at[v]][0] if return_to_depot and route.stops else 0)
    return Plan(routes, unassigned, sum(r.drive_minutes for r in routes), late, "first-come baseline")


def why_unassigned(depot: tuple[float, float], vehicles: list[PlanVehicle], stop: PlanStop, minutes) -> tuple[str, int]:
    """The main reason a stop could not be fitted, checked in order:

    * ("capacity", biggest_kg): its load is more than the biggest vehicle can carry;
    * ("too_early", drive_min): even driving straight there from the depot arrives after the window ends;
    * ("combination", 0): it fits on its own, but not together with the other stops and windows.
    """
    caps = [v.capacity_kg for v in vehicles]
    if stop.load_kg and caps and all(caps):
        biggest = max(caps)
        if stop.load_kg > biggest:
            return "capacity", biggest
    drive = round(minutes([haversine_km(depot[0], depot[1], stop.lat, stop.lng)])[0])
    if stop.window_end is not None and drive > stop.window_end:
        return "too_early", drive
    return "combination", 0
