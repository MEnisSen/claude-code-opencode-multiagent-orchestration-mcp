#!/bin/bash
# Quick verification script for Claude Code + Opencode Orchestration setup

set -e

# Colors
GREEN='\033[0;32m'
RED='\033[0;31m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

echo -e "${BLUE}======================================${NC}"
echo -e "${BLUE}Installation Verification Script${NC}"
echo -e "${BLUE}======================================${NC}\n"

# Check Python
echo -e "${YELLOW}[1/8]${NC} Checking Python version..."
if command -v python3 &> /dev/null; then
    PYTHON_VERSION=$(python3 --version | awk '{print $2}')
    echo -e "${GREEN}✓${NC} Python $PYTHON_VERSION found"
else
    echo -e "${RED}✗${NC} Python 3 not found"
    exit 1
fi

# Check tmux
echo -e "${YELLOW}[2/8]${NC} Checking tmux..."
if command -v tmux &> /dev/null; then
    TMUX_VERSION=$(tmux -V | awk '{print $2}')
    echo -e "${GREEN}✓${NC} tmux $TMUX_VERSION found"
else
    echo -e "${RED}✗${NC} tmux not found. Install with: sudo apt install tmux"
    exit 1
fi

# Check Ollama
echo -e "${YELLOW}[3/8]${NC} Checking Ollama..."
if command -v ollama &> /dev/null; then
    echo -e "${GREEN}✓${NC} Ollama found"
else
    echo -e "${RED}✗${NC} Ollama not found. Install from: https://ollama.com/install"
    exit 1
fi

# Check Ollama is running
echo -e "${YELLOW}[4/8]${NC} Checking Ollama service..."
if pgrep -x "ollama" > /dev/null; then
    echo -e "${GREEN}✓${NC} Ollama service is running"
else
    echo -e "${RED}✗${NC} Ollama service not running. Start with: ollama serve"
    exit 1
fi

# Check qwen3:latest model
echo -e "${YELLOW}[5/8]${NC} Checking qwen3:latest model..."
if ollama list | grep -q "qwen3:latest"; then
    echo -e "${GREEN}✓${NC} qwen3:latest model found"
else
    echo -e "${RED}✗${NC} qwen3:latest model not found. Pull with: ollama pull qwen3:latest"
    exit 1
fi

# Check Opencode
echo -e "${YELLOW}[6/8]${NC} Checking Opencode..."
if command -v opencode &> /dev/null; then
    echo -e "${GREEN}✓${NC} Opencode found"
else
    echo -e "${RED}✗${NC} Opencode not found. Install with: pip install opencode"
    exit 1
fi

# Check Python dependencies
echo -e "${YELLOW}[7/8]${NC} Checking Python dependencies..."
if python3 -c "import mcp; import psutil" 2>/dev/null; then
    echo -e "${GREEN}✓${NC} Python dependencies installed"
else
    echo -e "${RED}✗${NC} Python dependencies missing. Install with: pip install -r requirements.txt"
    exit 1
fi

# Check server.py exists
echo -e "${YELLOW}[8/8]${NC} Checking server.py..."
if [ -f "server.py" ]; then
    echo -e "${GREEN}✓${NC} server.py found"
else
    echo -e "${RED}✗${NC} server.py not found. Are you in the correct directory?"
    exit 1
fi

echo -e "\n${GREEN}======================================${NC}"
echo -e "${GREEN}✓ All checks passed!${NC}"
echo -e "${GREEN}======================================${NC}\n"

echo -e "${BLUE}Next steps:${NC}"
echo -e "1. Run full tests: ${YELLOW}python3 test_server.py${NC}"
echo -e "2. Configure Claude Code: ${YELLOW}claude mcp add opencode-orchestrator -- python3 $(pwd)/server.py${NC}"
echo -e "3. Start using: ${YELLOW}claude code${NC}\n"

echo -e "${BLUE}Documentation:${NC}"
echo -e "• Quick Start: ${YELLOW}cat QUICKSTART.md${NC}"
echo -e "• Setup Guide: ${YELLOW}cat SETUP.md${NC}"
echo -e "• Examples: ${YELLOW}cat EXAMPLES.md${NC}\n"

echo -e "${GREEN}Installation verified successfully! 🎉${NC}\n"

