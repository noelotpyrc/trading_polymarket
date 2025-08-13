# Data Processing Scripts

Collection of scripts for fetching and processing Polymarket data via official APIs.

## Scripts Overview

### `fetch_gamma_events.py`
Fetches event metadata from Polymarket's Gamma API with filtering and pagination support.
- **Input**: Date ranges, volume/liquidity filters
- **Output**: Event data (JSON/CSV/Parquet)
- **Use**: Initial data discovery and event catalog building

### `fetch_all_price_history.py` 
Downloads historical price data for all markets from events data.
- **Input**: Events JSON file
- **Output**: Price history CSVs organized by condition ID
- **Use**: Building price datasets for analysis and modeling

### `fetch_trades_backfill.py`
Comprehensive trades data collector with resumable pagination and checkpointing.
- **Input**: Events JSON file
- **Output**: Trade records (JSONL) + checkpoint file
- **Use**: Collecting complete trade history for market analysis

### `run_price_fetch.py`
Quick runner script for price history collection with interactive prompts.
- **Input**: Hardcoded events file path
- **Output**: Price history data
- **Use**: Convenient price data collection for testing

### `api_endpoint_tester.py`
Diagnostic tool for testing Polymarket API endpoints with various parameters.
- **Input**: API parameters and filters
- **Output**: API response analysis
- **Use**: API exploration, debugging, and endpoint validation

## Default Output Location
All scripts default to `/Volumes/Extreme SSD/trading_data/polymarket/` with subdirectories:
- `events/` - Event metadata
- `price_history/` - Historical prices by market
- `trades/` - Trade data and checkpoints