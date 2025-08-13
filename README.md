# Polymarket trading exploration

## 🎯 Project Purpose

This project aims to build a quant trading process for polymarket markets

## 📊 Current Status: Data Pipeline Development

**✅ Completed:**
- Comprehensive data collection infrastructure for Polymarket APIs
- Event discovery and metadata extraction (149 events, 503 markets)
- Price history fetching with proper error handling and rate limiting
- Trade data backfilling with resumable checkpointing
- API research and documentation

**🚧 In Progress:**
- Historical data collection (events ✅, prices 10% complete, trades 0%)
- Data stored on external SSD for performance and capacity

**⏳ Planned:**
- Exploratory data analysis
- Modeling methods exploration
- Choosing models and strategies

## 🚀 Quick Start

### 1. Installation

```bash
# Clone repository
cd polymarket/

# Install dependencies
pip install -r requirements.txt
```

### 2. Collect Historical Data

```bash
# Collect resolved markets with >$10K volume
python polymarket_historical.py \
    --volume_min 10000 \
    --output_dir ./data \
    --format all
```
