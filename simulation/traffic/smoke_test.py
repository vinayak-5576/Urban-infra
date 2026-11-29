import os
import sys
import subprocess
import tempfile
import sumolib
import traci

def run_smoke_test():
    print("=" * 60)
    print("Running SUMO + TraCI 60s Smoke Test...")
    print("=" * 60)

    netconvert_bin = sumolib.checkBinary("netconvert")
    sumo_bin = sumolib.checkBinary("sumo")

    print(f"netconvert: {netconvert_bin}")
    print(f"sumo:       {sumo_bin}")

    with tempfile.TemporaryDirectory() as tmpdir:
        nod_file = os.path.join(tmpdir, "smoke.nod.xml")
        edg_file = os.path.join(tmpdir, "smoke.edg.xml")
        net_file = os.path.join(tmpdir, "smoke.net.xml")
        rou_file = os.path.join(tmpdir, "smoke.rou.xml")

        # 1. Tiny node definition (500m single segment)
        with open(nod_file, "w", encoding="utf-8") as f:
            f.write("""<nodes>
    <node id="node_start" x="0.0" y="0.0" />
    <node id="node_end" x="500.0" y="0.0" />
</nodes>""")

        # 2. Tiny edge definition
        with open(edg_file, "w", encoding="utf-8") as f:
            f.write("""<edges>
    <edge id="edge_main" from="node_start" to="node_end" numLanes="2" speed="13.9" />
</edges>""")

        # 3. Run netconvert
        cmd_nc = [netconvert_bin, "--node-files", nod_file, "--edge-files", edg_file, "-o", net_file, "--no-warnings"]
        res_nc = subprocess.run(cmd_nc, capture_output=True, text=True)
        if res_nc.returncode != 0:
            raise RuntimeError(f"netconvert failed: {res_nc.stderr}")
        print("  [✓] netconvert successfully created smoke.net.xml")

        # 4. Tiny demand route definition
        with open(rou_file, "w", encoding="utf-8") as f:
            f.write("""<routes>
    <vType id="car" accel="2.0" decel="4.5" sigma="0.5" length="5.0" minGap="2.5" maxSpeed="13.9"/>
    <route id="r_main" edges="edge_main"/>
    <vehicle id="veh_0" type="car" route="r_main" depart="0"/>
    <vehicle id="veh_1" type="car" route="r_main" depart="5"/>
    <vehicle id="veh_2" type="car" route="r_main" depart="10"/>
</routes>""")

        # 5. Run SUMO for 60 seconds via TraCI
        sumo_cmd = [
            sumo_bin,
            "-n", net_file,
            "-r", rou_file,
            "--no-step-log", "true",
            "--time-to-teleport", "-1",
            "--no-warnings", "true"
        ]

        traci.start(sumo_cmd)
        step = 0
        active_vehicles = 0
        arrived_vehicles = 0
        try:
            while step < 60:
                traci.simulationStep()
                active_vehicles = max(active_vehicles, traci.vehicle.getIDCount())
                arrived_vehicles += traci.simulation.getArrivedNumber()
                step += 1
            print(f"  [✓] TraCI executed 60s simulation (step={step}).")
            print(f"      Peak active vehicles: {active_vehicles}, Total arrived: {arrived_vehicles}")
        finally:
            traci.close()
            print("  [✓] TraCI closed cleanly. No orphan processes.")

    print("=" * 60)
    print("SUMO + TraCI Smoke Test PASSED.")
    print("=" * 60)

if __name__ == "__main__":
    run_smoke_test()
