"""Turn a running stitch's centerline into lines the needle can follow without lifting.

A centerline can branch, like the strokes of an "m". Ink/Stitch sews every subpath of
a path on its own and joins ends closer than 3 mm with a plain straight stitch, which
draws a line straight across the letter. So each connected piece of a centerline
becomes one continuous line that covers every branch, sewing back over a branch where
it has to, the way you would trace the letter with a pen without lifting it.

How: the branches form a small graph. A line can cover every branch exactly once only
when at most two junctions or ends have an odd number of branches (an Euler path).
Odd points are paired up, closest pairs first, and the shortest way between each pair
is sewn twice. The two odd points left over become the start and end of the line."""

from __future__ import annotations

import heapq
import itertools
from collections import defaultdict
from dataclasses import dataclass

from shapely.geometry import LineString, MultiLineString

# Ends closer than this (mm) are the same point. Centerlines are already snapped
# to a 0.000001 mm grid, so this only absorbs float noise.
SNAP_DECIMALS = 6

Node = tuple[float, float]


@dataclass(frozen=True)
class _Edge:
    start: Node
    end: Node
    coords: tuple[Node, ...]  # from start to end
    length: float

    def other_end(self, node: Node) -> Node:
        return self.end if node == self.start else self.start

    def coords_from(self, node: Node) -> tuple[Node, ...]:
        return self.coords if node == self.start else self.coords[::-1]


def route(lines: MultiLineString) -> MultiLineString:
    """One continuous line per connected piece, covering every branch."""
    edges = _edges(lines)
    return MultiLineString([_run(edges, piece) for piece in _pieces(edges)])


def _edges(lines: MultiLineString) -> list[_Edge]:
    edges = []
    for line in lines.geoms:
        if line.length == 0:
            continue
        coords = [(float(x), float(y)) for x, y in line.coords]
        start, end = _key(coords[0]), _key(coords[-1])
        coords[0], coords[-1] = start, end
        edges.append(_Edge(start, end, tuple(coords), line.length))
    return edges


def _key(point: Node) -> Node:
    return (round(point[0], SNAP_DECIMALS), round(point[1], SNAP_DECIMALS))


def _pieces(edges: list[_Edge]) -> list[list[int]]:
    """Group edge numbers into connected pieces, in the order they first appear."""
    parent: dict[Node, Node] = {}

    def find(node: Node) -> Node:
        parent.setdefault(node, node)
        while parent[node] != node:
            parent[node] = parent[parent[node]]
            node = parent[node]
        return node

    for edge in edges:
        parent[find(edge.start)] = find(edge.end)
    pieces: dict[Node, list[int]] = {}
    for number, edge in enumerate(edges):
        pieces.setdefault(find(edge.start), []).append(number)
    return list(pieces.values())


def _run(edges: list[_Edge], piece: list[int]) -> LineString:
    passes = piece + _extra_passes(edges, piece)
    adjacency: dict[Node, list[int]] = defaultdict(list)
    for pass_number, edge_number in enumerate(passes):
        edge = edges[edge_number]
        adjacency[edge.start].append(pass_number)
        if edge.end != edge.start:
            adjacency[edge.end].append(pass_number)
    odd = _odd_nodes(adjacency, passes, edges)
    start = min(odd) if odd else min(adjacency)  # leftmost, so lettering runs left to right
    return LineString(_euler_coords(edges, passes, adjacency, start))


def _extra_passes(edges: list[_Edge], piece: list[int]) -> list[int]:
    """Edges to sew a second time so that only two odd points are left."""
    degree: dict[Node, int] = defaultdict(int)
    for number in piece:
        degree[edges[number].start] += 1
        degree[edges[number].end] += 1
    odd = sorted(node for node, count in degree.items() if count % 2)
    if len(odd) <= 2:
        return []
    paths = {node: _shortest_paths(edges, piece, node) for node in odd}
    pairs = sorted(
        (paths[a][0][b], a, b) for a, b in itertools.combinations(odd, 2) if b in paths[a][0]
    )
    extra: list[int] = []
    left = set(odd)
    for _, a, b in pairs:
        if len(left) <= 2:
            break
        if a in left and b in left:
            extra += _path_edges(paths[a][1], a, b)
            left -= {a, b}
    return extra


def _shortest_paths(
    edges: list[_Edge], piece: list[int], source: Node
) -> tuple[dict[Node, float], dict[Node, tuple[Node, int]]]:
    """Dijkstra over the piece: distance to every node, and the edge used to get there."""
    neighbors: dict[Node, list[tuple[Node, int]]] = defaultdict(list)
    for number in piece:
        edge = edges[number]
        neighbors[edge.start].append((edge.end, number))
        neighbors[edge.end].append((edge.start, number))
    distance = {source: 0.0}
    came_from: dict[Node, tuple[Node, int]] = {}
    queue = [(0.0, source)]
    while queue:
        so_far, node = heapq.heappop(queue)
        if so_far > distance[node]:
            continue
        for other, number in neighbors[node]:
            candidate = so_far + edges[number].length
            if candidate < distance.get(other, float("inf")):
                distance[other] = candidate
                came_from[other] = (node, number)
                heapq.heappush(queue, (candidate, other))
    return distance, came_from


def _path_edges(came_from: dict[Node, tuple[Node, int]], source: Node, target: Node) -> list[int]:
    numbers = []
    node = target
    while node != source:
        node, number = came_from[node]
        numbers.append(number)
    return numbers


def _odd_nodes(
    adjacency: dict[Node, list[int]], passes: list[int], edges: list[_Edge]
) -> list[Node]:
    # A loop that starts and ends at the same node counts twice there.
    def degree(node: Node) -> int:
        loops = sum(edges[passes[p]].start == edges[passes[p]].end for p in adjacency[node])
        return len(adjacency[node]) + loops

    return [node for node in adjacency if degree(node) % 2]


def _euler_coords(
    edges: list[_Edge], passes: list[int], adjacency: dict[Node, list[int]], start: Node
) -> list[Node]:
    """Hierholzer's algorithm: walk every pass once, splicing in loops as they close."""
    used = [False] * len(passes)
    next_index: dict[Node, int] = defaultdict(int)
    stack: list[tuple[Node, int | None]] = [(start, None)]
    walk: list[tuple[Node, int | None]] = []
    while stack:
        node = stack[-1][0]
        options = adjacency[node]
        while next_index[node] < len(options) and used[options[next_index[node]]]:
            next_index[node] += 1
        if next_index[node] == len(options):
            walk.append(stack.pop())
            continue
        pass_number = options[next_index[node]]
        used[pass_number] = True
        stack.append((edges[passes[pass_number]].other_end(node), pass_number))
    walk.reverse()
    coords = [start]
    for (previous, _), (_, pass_number) in zip(walk, walk[1:]):
        coords.extend(edges[passes[pass_number]].coords_from(previous)[1:])
    return coords
