"""Exact residual matching for V2. All inputs describe a single pool.

Each teacher may occupy at most one position per slot. Existing bookings are
fixed. A pool has at most one morning and one evening slot per date.
"""
from collections import deque
from .allocation_v2_validation import AllocationValidationError


def match_remaining(quotas, capacities, booked=()):
    """Return (teacher, slot) pairs completing the pool, or raise.

    Uses a capacitated bipartite maximum flow. No database dependencies.
    """
    left, seats = dict(quotas), dict(capacities)
    if any(type(n) is not int or n < 0 for n in (*left.values(), *seats.values())):
        raise AllocationValidationError('Invalid duty quota or slot capacity.')
    fixed = set()
    for t, s in booked:
        if t not in left or s not in seats or (t, s) in fixed:
            raise AllocationValidationError('Invalid or duplicate existing booking.')
        fixed.add((t, s))
        left[t] -= 1
        seats[s] -= 1
    if min([0, *left.values(), *seats.values()]) < 0:
        raise AllocationValidationError('Existing bookings exceed a quota or slot capacity.')
    total = sum(left.values())
    if total != sum(seats.values()):
        raise AllocationValidationError('Remaining duties and slot capacity do not match.')
    if not total:
        return []
    teachers = sorted((t for t in left if left[t]), key=lambda t: -left[t])
    slots = sorted((s for s in seats if seats[s]), key=lambda s: -seats[s])
    sink = 1 + len(teachers) + len(slots)
    graph = [[] for _ in range(sink + 1)]

    def add(u, v, cap):
        edge = [v, cap, len(graph[v])]
        graph[u].append(edge)
        graph[v].append([u, 0, len(graph[u])-1])
        return edge

    edges = []
    for i, t in enumerate(teachers, 1):
        add(0, i, left[t])
        for j, s in enumerate(slots, 1 + len(teachers)):
            if (t, s) not in fixed:
                edges.append((t, s, add(i, j, 1)))
    for j, s in enumerate(slots, 1 + len(teachers)):
        add(j, sink, seats[s])
    flow = 0
    while flow < total:
        levels = [-1] * len(graph)
        levels[0] = 0
        q = deque([0])
        while q:
            u = q.popleft()
            for v, cap, _ in graph[u]:
                if cap and levels[v] < 0:
                    levels[v] = levels[u] + 1
                    q.append(v)
        if levels[sink] < 0:
            raise AllocationValidationError('This booking configuration leaves duties that cannot be scheduled.')
        cursor = [0] * len(graph)
        def send(u, amount):
            if u == sink:
                return amount
            while cursor[u] < len(graph[u]):
                e = graph[u][cursor[u]]
                v, cap, rev = e
                if cap and levels[v] == levels[u] + 1:
                    pushed = send(v, min(amount, cap))
                    if pushed:
                        e[1] -= pushed
                        graph[v][rev][1] += pushed
                        return pushed
                cursor[u] += 1
            return 0
        while flow < total:
            amount = send(0, total-flow)
            if not amount:
                break
            flow += amount
    return [(t, s) for t, s, e in edges if e[1] == 0]
