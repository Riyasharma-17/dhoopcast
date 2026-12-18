import math, heapq
from shapely.geometry import Polygon, LineString, box
from shapely.ops import unary_union

def shadow_of(poly: Polygon, height_m, elev_deg, az_deg):
    """Approximate shadow = footprint U swept quad of every edge (exact for any simple footprint,
    including L-shaped / courtyard, unlike a single convex hull)."""
    if elev_deg <= 0.5:
        return None
    L = height_m / math.tan(math.radians(elev_deg))
    # shadow falls opposite the sun: direction az+180 (az clockwise from north)
    ang = math.radians((az_deg + 180) % 360)
    dx, dy = L*math.sin(ang), L*math.cos(ang)   # metres, x=east, y=north
    ring = list(poly.exterior.coords)
    quads = [Polygon([a, b, (b[0]+dx, b[1]+dy), (a[0]+dx, a[1]+dy)]).buffer(0)
             for a, b in zip(ring[:-1], ring[1:])]
    return unary_union([poly] + quads)

def hull_shadow(poly, height_m, elev_deg, az_deg):
    s = shadow_of(poly, height_m, elev_deg, az_deg)
    return None if s is None else s.convex_hull

def shade_fraction(seg: LineString, shadows):
    if seg.length == 0: return 0.0
    return min(1.0, seg.intersection(shadows).length / seg.length)

def dijkstra(adj, src, dst, w):
    """adj[u] = list of (v, length_m, shade_frac). cost = length*(1 + w*shade)."""
    dist, prev, pq = {src: 0.0}, {}, [(0.0, src)]
    while pq:
        d, u = heapq.heappop(pq)
        if u == dst: break
        if d > dist.get(u, 1e18): continue
        for v, ln, sh in adj.get(u, []):
            nd = d + ln*(1 + w*sh)
            if nd < dist.get(v, 1e18):
                dist[v], prev[v] = nd, u
                heapq.heappush(pq, (nd, v))
    path, n = [dst], dst
    while n != src: n = prev[n]; path.append(n)
    return path[::-1]

if __name__ == "__main__":
    # L-shaped building (metres), 15 m tall; sun elev 20 deg from south-east (az 135) -> shadow to NW
    L_shape = Polygon([(0,0),(20,0),(20,8),(8,8),(8,20),(0,20)])
    s_union = shadow_of(L_shape, 15, 20, 135)
    s_hull  = hull_shadow(L_shape, 15, 20, 135)
    print("L-shape area (m2):", round(L_shape.area,1))
    print("swept-quad shadow area:", round(s_union.area,1))
    print("convex-hull shadow area:", round(s_hull.area,1),
          "-> overfill", round(100*(s_hull.area-s_union.area)/s_union.area,1), "%")
    # toy routing: two routes A->B, direct is shaded, detour is sunny
    sh = {"s": box(-5,-5,105,5)}  # shaded band along y=0
    direct = LineString([(0,0),(100,0)]); detour = LineString([(0,0),(0,40)])
    print("direct shade frac:", shade_fraction(direct, s_union.union(sh["s"])))
    adj = {"A":[("B",100,1.0),("C",40,0.0)], "C":[("D",100,0.0)], "D":[("B",40,0.0)], "B":[]}
    for w in (0, 2.5):
        p = dijkstra(adj, "A", "B", w)
        tot = sum(next(l for v,l,s in adj[a] if v==b) for a,b in zip(p[:-1],p[1:]))
        print("w=",w,"path",p,"len",tot)
