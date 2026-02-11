#!/usr/bin/env python3
"""
Test script for the Opencode Orchestrator MCP Server
Run this to verify your setup is working correctly
"""

import json
import subprocess
import time
import sys
from pathlib import Path

class Colors:
    GREEN = '\033[92m'
    RED = '\033[91m'
    YELLOW = '\033[93m'
    BLUE = '\033[94m'
    RESET = '\033[0m'

def print_test(name, passed, message=""):
    status = f"{Colors.GREEN}✓ PASS{Colors.RESET}" if passed else f"{Colors.RED}✗ FAIL{Colors.RESET}"
    print(f"{status} - {name}")
    if message:
        print(f"  {message}")

def run_command(cmd, timeout=10):
    """Run a command and return success, output"""
    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            shell=isinstance(cmd, str)
        )
        return result.returncode == 0, result.stdout.strip(), result.stderr.strip()
    except subprocess.TimeoutExpired:
        return False, "", "Command timed out"
    except Exception as e:
        return False, "", str(e)

def test_python_version():
    """Test Python version is 3.10+"""
    version = sys.version_info
    passed = version.major == 3 and version.minor >= 10
    print_test(
        "Python Version (3.10+)",
        passed,
        f"Found Python {version.major}.{version.minor}.{version.micro}"
    )
    return passed

def test_tmux_installed():
    """Test tmux is installed"""
    success, output, _ = run_command(['tmux', '-V'])
    print_test("tmux installed", success, output if success else "tmux not found")
    return success

def test_ollama_installed():
    """Test Ollama is installed"""
    success, output, _ = run_command(['which', 'ollama'])
    print_test("Ollama installed", success, output if success else "ollama not found")
    return success

def test_ollama_running():
    """Test Ollama service is running"""
    success, output, _ = run_command(['pgrep', '-f', 'ollama'])
    print_test("Ollama running", success, "Process found" if success else "Ollama not running")
    return success

def test_ollama_model():
    """Test qwen3:latest model is available"""
    success, output, _ = run_command(['ollama', 'list'], timeout=5)
    has_model = success and 'qwen3:latest' in output
    print_test("qwen3:latest model available", has_model, 
               "Model found" if has_model else "Run: ollama pull qwen3:latest")
    return has_model

def test_opencode_installed():
    """Test Opencode is installed"""
    success, output, _ = run_command(['which', 'opencode'])
    print_test("Opencode installed", success, output if success else "Run: pip install opencode")
    return success

def test_dependencies():
    """Test Python dependencies"""
    try:
        import mcp
        import psutil
        print_test("Python dependencies", True, "All required packages installed")
        return True
    except ImportError as e:
        print_test("Python dependencies", False, f"Missing: {e.name}. Run: pip install -r requirements.txt")
        return False

def test_config_file():
    """Test config.json exists and is valid"""
    config_path = Path(__file__).parent / "config.json"
    if not config_path.exists():
        print_test("Configuration file", False, "config.json not found")
        return False
    
    try:
        with open(config_path, 'r') as f:
            config = json.load(f)
        
        # Check required keys
        required_keys = ['ollama', 'opencode', 'tmux', 'monitoring', 'logging']
        missing_keys = [k for k in required_keys if k not in config]
        
        if missing_keys:
            print_test("Configuration file", False, f"Missing keys: {missing_keys}")
            return False
        
        print_test("Configuration file", True, "Valid JSON with all required keys")
        return True
    except json.JSONDecodeError as e:
        print_test("Configuration file", False, f"Invalid JSON: {e}")
        return False

def test_server_file():
    """Test server.py exists and is executable"""
    server_path = Path(__file__).parent / "server.py"
    exists = server_path.exists()
    
    if exists:
        # Try to compile it
        try:
            with open(server_path, 'r') as f:
                compile(f.read(), server_path, 'exec')
            print_test("Server file", True, "server.py is valid Python")
            return True
        except SyntaxError as e:
            print_test("Server file", False, f"Syntax error: {e}")
            return False
    else:
        print_test("Server file", False, "server.py not found")
        return False

def test_tmux_socket():
    """Test tmux can create a test socket"""
    session_name = "test_mcp_server"
    socket_name = "opencode_orchestrator"
    
    # Try to create a test session
    success, _, _ = run_command([
        'tmux', '-L', socket_name, 'new-session', 
        '-d', '-s', session_name, 'echo test'
    ])
    
    if success:
        # Clean up
        run_command(['tmux', '-L', socket_name, 'kill-session', '-t', session_name])
        print_test("tmux socket", True, "Can create sessions with custom socket")
        return True
    else:
        print_test("tmux socket", False, "Failed to create tmux session")
        return False

def test_working_directory():
    """Test working directory can be created"""
    try:
        with open(Path(__file__).parent / "config.json", 'r') as f:
            config = json.load(f)
        
        workdir = Path(config['opencode']['working_directory'])
        workdir.mkdir(parents=True, exist_ok=True)
        
        # Test write permissions
        test_file = workdir / "test_write"
        test_file.write_text("test")
        test_file.unlink()
        
        print_test("Working directory", True, f"Can create and write to {workdir}")
        return True
    except Exception as e:
        print_test("Working directory", False, f"Error: {e}")
        return False

def test_ollama_connection():
    """Test Ollama API is accessible"""
    success, output, _ = run_command(
        ['ollama', 'run', 'qwen3:latest', 'Say OK'], 
        timeout=30
    )
    
    if success and output:
        print_test("Ollama connection", True, "Successfully communicated with model")
        return True
    else:
        print_test("Ollama connection", False, "Could not communicate with model")
        return False

def run_all_tests():
    """Run all tests"""
    print(f"\n{Colors.BLUE}=== Opencode Orchestrator MCP Server Tests ==={Colors.RESET}\n")
    
    tests = [
        ("System Requirements", [
            test_python_version,
            test_tmux_installed,
            test_ollama_installed,
            test_opencode_installed,
        ]),
        ("Dependencies", [
            test_dependencies,
        ]),
        ("Configuration", [
            test_config_file,
            test_server_file,
        ]),
        ("Runtime Tests", [
            test_ollama_running,
            test_ollama_model,
            test_tmux_socket,
            test_working_directory,
        ]),
        ("Integration Tests", [
            test_ollama_connection,
        ])
    ]
    
    results = []
    
    for category, category_tests in tests:
        print(f"\n{Colors.YELLOW}[{category}]{Colors.RESET}")
        for test in category_tests:
            result = test()
            results.append(result)
            time.sleep(0.1)  # Brief pause between tests
    
    # Summary
    total = len(results)
    passed = sum(results)
    failed = total - passed
    
    print(f"\n{Colors.BLUE}{'='*60}{Colors.RESET}")
    print(f"Total Tests: {total}")
    print(f"{Colors.GREEN}Passed: {passed}{Colors.RESET}")
    if failed > 0:
        print(f"{Colors.RED}Failed: {failed}{Colors.RESET}")
    print(f"{Colors.BLUE}{'='*60}{Colors.RESET}\n")
    
    if failed == 0:
        print(f"{Colors.GREEN}✓ All tests passed! Your setup is ready.{Colors.RESET}")
        print(f"\nNext steps:")
        print(f"1. Configure MCP server in Claude Code (see SETUP.md)")
        print(f"2. Start Claude Code and verify tools are available")
        print(f"3. Try creating a test agent")
        return 0
    else:
        print(f"{Colors.RED}✗ Some tests failed. Please fix the issues above.{Colors.RESET}")
        print(f"\nRefer to SETUP.md for troubleshooting guidance.")
        return 1

if __name__ == "__main__":
    exit_code = run_all_tests()
    sys.exit(exit_code)

