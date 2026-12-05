"""Run the basic HTTP demonstrations through the load balancer."""

import time
import requests

BASE = "http://127.0.0.1:8000"


def main():
    print("=== Balancer instance pool ===")
    print(requests.get(f"{BASE}/instances", timeout=3).json())

    print("\n=== Nine Round Robin requests ===")
    for number in range(1, 10):
        response = requests.get(f"{BASE}/process", timeout=5)
        response.raise_for_status()
        print(f"{number}: {response.json()['instance_id']}")

    print("\n=== Shared counter demonstration ===")
    for _ in range(30):
        response = requests.post(f"{BASE}/visits", timeout=5)
        response.raise_for_status()
    for number in range(1, 4):
        response = requests.get(f"{BASE}/visits", timeout=5)
        response.raise_for_status()
        print(f"GET /visits {number}: {response.json()}")
        time.sleep(0.1)


if __name__ == "__main__":
    main()
