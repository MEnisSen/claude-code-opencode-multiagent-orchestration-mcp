# Claude Code + Opencode Multi-Agent Orchestration System

A powerful MCP (Model Context Protocol) server that enables Claude Code to orchestrate multiple Opencode agents in parallel using tmux sessions. This system allows Claude Code to act as the main orchestrator, delegating tasks to specialized Opencode agents running with local Ollama models.

## Features

- 🚀 **Parallel Agent Execution**: Spawn multiple Opencode agents in isolated tmux sessions
- 🎯 **Task Orchestration**: Claude Code delegates and tracks tasks across agents
- 📊 **Real-time Monitoring**: Track agent progress and status in real-time
- 📝 **Session Logging**: Automatic logging to `.claude_logs/` for tracking and manual inspection
- 🔄 **Result Aggregation**: Collect and synthesize work from all parallel agents
- 🤖 **Local LLM Support**: Uses Ollama with qwen3:latest model
- 🛠️ **Extensive Tmux Tools**: Comprehensive session management capabilities

## Architecture

```
Claude Code (Orchestrator)
    │
    ├── MCP Server (This tool)
    │   ├── Tmux Session Manager
    │   ├── Opencode Agent Launcher
    │   └── Progress Tracker
    │
    └── Multiple Opencode Agents (Workers)
        ├── Agent 1 (tmux session)
        ├── Agent 2 (tmux session)
        └── Agent N (tmux session)
```

## Requirements

- Python 3.10+
- tmux
- Opencode CLI
- Ollama with qwen3:latest model
- Claude Code CLI

## Installation

1. Install dependencies:
```bash
pip install -r requirements.txt
```

2. Verify Ollama is running with qwen3:latest:
```bash
ollama list | grep qwen3:latest
```

3. Verify Opencode is installed:
```bash
opencode --version
```

4. Configure the MCP server in Claude Code:
```bash
# Add to your Claude Code MCP configuration
claude mcp add opencode-orchestrator -- python /home/enis/Desktop/claude_opencode_multiagent/server.py
```

## Usage

Once configured, Claude Code will have access to these tools:

### Agent Management
- `create_agent_session`: Spawn a new Opencode agent in a tmux session
- `list_agent_sessions`: View all active agent sessions
- `kill_agent_session`: Terminate a specific agent session
- `kill_all_agent_sessions`: Clean up all agent sessions

### Task Execution
- `send_task_to_agent`: Send a task/command to a specific agent
- `execute_task_in_new_agent`: Create agent and execute task in one step

### Monitoring
- `get_agent_output`: Capture current output from an agent
- `get_agent_status`: Check if agent is active and responsive
- `monitor_all_agents`: Get status overview of all agents

### Communication
- `send_keys_to_agent`: Send keyboard input to agent session
- `interrupt_agent`: Send interrupt signal (Ctrl+C) to agent

## Session Tracking

All agent sessions are automatically logged to `.claude_logs/`:

```bash
# View active session logs
ls -la .claude_logs/

# Read a specific agent's log
cat .claude_logs/opencode_agent_frontend_1234567.txt

# Manually connect to an agent's tmux session
tmux -L opencode_orchestrator attach-session -t opencode_agent_frontend_1234567
# Detach: Ctrl+B then D
```

Each log file contains:
- Session creation details
- Task description
- Manual connection command
- Session updates (tasks sent, output captured, etc.)
- Captured terminal output

## Example Workflow

Claude Code can orchestrate work like this:

```
1. User: "I need to refactor the authentication module, add tests, and update docs"

2. Claude Code analyzes and creates task plan:
   - Task 1: Refactor auth module
   - Task 2: Write comprehensive tests
   - Task 3: Update documentation

3. Claude Code spawns 3 Opencode agents:
   agent_1 = create_agent_session("auth_refactor")
   agent_2 = create_agent_session("testing")
   agent_3 = create_agent_session("documentation")

4. Delegates tasks:
   send_task_to_agent(agent_1, "Refactor the authentication module...")
   send_task_to_agent(agent_2, "Write tests for authentication...")
   send_task_to_agent(agent_3, "Update auth documentation...")

5. Monitors progress:
   while not all_complete:
       status = monitor_all_agents()
       # Review outputs and provide feedback

6. Aggregates results:
   - Collects all changes
   - Reviews for consistency
   - Merges work together
```

## System Prompts

The MCP server includes carefully crafted system prompts that guide Claude Code on:
- When to use parallel agents vs sequential work
- How to break down complex tasks
- Best practices for task delegation
- Monitoring strategies
- Result aggregation patterns

## Advanced Features

### Session Persistence
- Sessions remain active even if Claude Code restarts
- Can reconnect to existing sessions

### Error Recovery
- Automatic detection of stuck agents
- Retry mechanisms
- Graceful degradation

### Resource Management
- Configurable max concurrent agents
- Memory and CPU monitoring
- Automatic cleanup of completed sessions

## Configuration

Edit `config.json` to customize:
- Default Ollama model
- Max concurrent agents
- Session timeout settings
- Working directory for agents
- Log levels and output formats

## Troubleshooting

### Agents not starting
- Check tmux is installed: `tmux -V`
- Verify Ollama is running: `ollama list`
- Check Opencode installation: `which opencode`

### Sessions not visible
- List all tmux sessions: `tmux ls`
- Check MCP server logs: `tail -f mcp_server.log`

### Model issues
- Verify model: `ollama run qwen3:latest "Hello"`
- Check Opencode config: `cat ~/.config/opencode/config.json`

## Development

To extend this system:

1. Add new tools in `server.py`
2. Update tool schemas in `tools/` directory
3. Test with: `python test_server.py`

## Contributing

This is a local tool for personal use, but feel free to adapt and extend!

## License

MIT License

