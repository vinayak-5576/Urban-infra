"""
CivicIntel Stage S3: Spatial Snapper Utility
Snaps arbitrary (lat, lon) coordinates to the nearest roadway edge in the SUMO network.
"""

from typing import Optional, Tuple
import sumolib


def get_network(net_file: str = "simulation/traffic/networks/whitefield_corridor.net.xml") -> sumolib.net.Net:
    """Load and return the SUMO network."""
    return sumolib.net.readNet(net_file)


def snap(
    lat: float,
    lon: float,
    net: Optional[sumolib.net.Net] = None,
    net_file: str = "simulation/traffic/networks/whitefield_corridor.net.xml",
    search_radius_m: float = 50.0
) -> Tuple[str, float]:
    """
    Snaps a geographic (lat, lon) coordinate to the nearest edge ID.
    
    Args:
        lat: Latitude in decimal degrees (e.g. 12.986444)
        lon: Longitude in decimal degrees (e.g. 77.744861)
        net: Optional pre-loaded sumolib Net object (for performance across repeated calls)
        net_file: Path to network XML file if net is not provided
        search_radius_m: Search radius in meters around the query coordinate
        
    Returns:
        Tuple of (edge_id: str, distance_meters: float)
        
    Raises:
        ValueError if no edge is found within search_radius_m.
    """
    if net is None:
        net = get_network(net_file)
        
    x, y = net.convertLonLat2XY(lon, lat)
    neighbors = net.getNeighboringEdges(x, y, r=search_radius_m)
    
    if not neighbors:
        # Retry with a larger radius up to 200m if search_radius_m was small
        if search_radius_m < 200.0:
            neighbors = net.getNeighboringEdges(x, y, r=200.0)
            
    if not neighbors:
        raise ValueError(
            f"No network edge found near coordinate ({lat:.6f}, {lon:.6f}) within search radius."
        )
        
    # Sort by Euclidean distance to edge geometry
    best_edge, dist = sorted(neighbors, key=lambda item: item[1])[0]
    return best_edge.getID(), float(dist)


def snap_edge_id(
    lat: float,
    lon: float,
    net: Optional[sumolib.net.Net] = None,
    net_file: str = "simulation/traffic/networks/whitefield_corridor.net.xml",
    search_radius_m: float = 50.0
) -> str:
    """Convenience function returning just the edge_id."""
    edge_id, _ = snap(lat, lon, net=net, net_file=net_file, search_radius_m=search_radius_m)
    return edge_id
