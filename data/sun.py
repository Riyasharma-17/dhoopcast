import math, datetime as dt

def solar_position(lat, lon, when_utc):
    """NOAA solar position. when_utc = naive UTC datetime.
    Returns (elevation_deg, azimuth_deg, clockwise from north)."""
    d = when_utc
    jd = (d - dt.datetime(2000,1,1,12)).total_seconds()/86400.0
    T = jd/36525.0
    L0 = (280.46646 + T*(36000.76983 + T*0.0003032)) % 360
    M = 357.52911 + T*(35999.05029 - 0.0001537*T)
    e = 0.016708634 - T*(0.000042037 + 0.0000001267*T)
    Mr = math.radians(M)
    C = (math.sin(Mr)*(1.914602 - T*(0.004817+0.000014*T))
         + math.sin(2*Mr)*(0.019993-0.000101*T) + math.sin(3*Mr)*0.000289)
    true_long = L0 + C
    omega = 125.04 - 1934.136*T
    lam = true_long - 0.00569 - 0.00478*math.sin(math.radians(omega))
    eps0 = 23.0 + (26.0 + (21.448 - T*(46.815 + T*(0.00059 - T*0.001813)))/60.0)/60.0
    eps = eps0 + 0.00256*math.cos(math.radians(omega))
    decl = math.degrees(math.asin(math.sin(math.radians(eps))*math.sin(math.radians(lam))))
    y = math.tan(math.radians(eps/2))**2
    eqt = 4*math.degrees(y*math.sin(2*math.radians(L0)) - 2*e*math.sin(Mr)
          + 4*e*y*math.sin(Mr)*math.cos(2*math.radians(L0))
          - 0.5*y*y*math.sin(4*math.radians(L0)) - 1.25*e*e*math.sin(2*Mr))
    minutes = d.hour*60 + d.minute + d.second/60.0
    tst = (minutes + eqt + 4*lon) % 1440
    ha = tst/4 - 180
    latr, decr, har = map(math.radians, (lat, decl, ha))
    cosz = math.sin(latr)*math.sin(decr) + math.cos(latr)*math.cos(decr)*math.cos(har)
    zen = math.degrees(math.acos(max(-1,min(1,cosz))))
    elev = 90 - zen
    az = math.degrees(math.atan2(math.sin(har), math.cos(har)*math.sin(latr) - math.tan(decr)*math.cos(latr))) + 180
    return elev, az % 360

if __name__ == "__main__":
    IST = dt.timedelta(hours=5, minutes=30)
    lat, lon = 28.6139, 77.2090  # Delhi
    print("Delhi, 20 Dec 2026")
    for hh, mm in [(7,0),(8,0),(9,0),(10,0),(12,0),(14,0),(16,0),(16,30),(17,0)]:
        ist = dt.datetime(2026,12,20,hh,mm)
        e,a = solar_position(lat, lon, ist-IST)
        L = 15/math.tan(math.radians(e)) if e>0 else float('inf')
        print(f"{hh:02d}:{mm:02d} IST elev={e:6.2f} az={a:6.1f}  shadow(15m)={L:7.1f} m")
    for name,(la,lo) in {"Chandigarh":(30.7333,76.7794),"Jaipur":(26.9124,75.7873),"Narasapur":(16.4333,81.7)}.items():
        e,a = solar_position(la,lo,dt.datetime(2026,12,20,12,0)-IST)
        print(name, "noon elev", round(e,1))
