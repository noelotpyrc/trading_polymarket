#!/usr/bin/env python3
"""
Quick runner script to fetch price histories from your events data.
"""

import os
from pathlib import Path
from fetch_all_price_history import PolymarketPriceHistoryFetcher

def main():
    # Define paths
    project_root = Path(__file__).parent.parent
    events_file = project_root / "data/events/gamma_events_test_jan2024.json"
    output_dir = Path("/Volumes/Extreme SSD/trading_data/polymarket/price_history")
    
    print(f"Events file: {events_file}")
    print(f"Output directory: {output_dir}")
    
    if not events_file.exists():
        print(f"ERROR: Events file not found: {events_file}")
        print("Available event files:")
        events_dir = project_root / "data/events"
        if events_dir.exists():
            for f in events_dir.glob("*.json"):
                print(f"  - {f}")
        return 1
    
    # Initialize fetcher
    fetcher = PolymarketPriceHistoryFetcher(
        output_dir=str(output_dir),
        rate_limit=0.3  # Be gentle with API
    )
    
    # Start with a small test batch
    print("Starting with 5 markets for testing...")
    fetcher.fetch_all_price_histories(
        events_file=str(events_file),
        max_markets=5
    )
    
    print("\nTest completed! Check the output directory for results.")
    print(f"Output location: {output_dir}")
    
    # Ask user if they want to continue with all markets
    response = input("\nProcess all markets? (y/N): ").strip().lower()
    if response == 'y':
        print("Processing all markets...")
        fetcher.fetch_all_price_histories(
            events_file=str(events_file),
            max_markets=None
        )
    
    return 0

if __name__ == "__main__":
    exit(main())


