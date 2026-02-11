#!/usr/bin/env python3
"""
MCP Server for Claude Code + Opencode Multi-Agent Orchestration
Provides tmux-based tools for managing parallel Opencode agents
"""

import asyncio
import json
import logging
import os
import subprocess
import sys
import time
from dataclasses import dataclass, asdict
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
import psutil

# MCP SDK imports
from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import Tool, TextContent

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('mcp_server.log'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

# Load configuration
CONFIG_PATH = Path(__file__).parent / "config.json"
with open(CONFIG_PATH, 'r') as f:
    CONFIG = json.load(f)

# Global state tracking
ACTIVE_SESSIONS: Dict[str, Dict[str, Any]] = {}


@dataclass
class AgentSession:
    """Represents an Opencode agent running in a tmux session"""
    session_id: str
    tmux_session: str
    task_description: str
    created_at: str
    status: str  # 'active', 'idle', 'error', 'completed'
    working_directory: str
    last_output: str = ""
    last_checked: Optional[str] = None


class TmuxManager:
    """Manages tmux sessions for Opencode agents"""
    
    def __init__(self, socket_name: str = None):
        self.socket_name = socket_name or CONFIG['tmux']['socket_name']
        self.base_cmd = ['tmux', '-L', self.socket_name]
    
    def run_tmux_command(self, args: List[str], capture_output=True) -> Tuple[bool, str]:
        """Execute a tmux command and return success status and output"""
        try:
            cmd = self.base_cmd + args
            result = subprocess.run(
                cmd,
                capture_output=capture_output,
                text=True,
                timeout=CONFIG['monitoring']['status_check_timeout']
            )
            return result.returncode == 0, result.stdout.strip()
        except subprocess.TimeoutExpired:
            logger.error(f"Tmux command timed out: {args}")
            return False, "Command timed out"
        except Exception as e:
            logger.error(f"Tmux command failed: {args}, error: {e}")
            return False, str(e)
    
    def session_exists(self, session_name: str) -> bool:
        """Check if a tmux session exists"""
        success, output = self.run_tmux_command(['has-session', '-t', session_name])
        return success
    
    def create_session(self, session_name: str, working_dir: str, detached=True) -> bool:
        """Create a new tmux session"""
        args = ['new-session', '-s', session_name, '-c', working_dir]
        if detached:
            args.append('-d')
        success, _ = self.run_tmux_command(args)
        return success
    
    def send_keys(self, session_name: str, keys: str, enter=True) -> bool:
        """Send keys to a tmux session"""
        args = ['send-keys', '-t', session_name, keys]
        if enter:
            args.append('Enter')
        success, _ = self.run_tmux_command(args)
        return success
    
    def capture_pane(self, session_name: str, lines: int = None) -> Tuple[bool, str]:
        """Capture output from a tmux pane"""
        lines = lines or CONFIG['tmux']['capture_pane_lines']
        args = ['capture-pane', '-t', session_name, '-p', '-S', f'-{lines}']
        return self.run_tmux_command(args)
    
    def list_sessions(self) -> List[str]:
        """List all active tmux sessions"""
        success, output = self.run_tmux_command(['list-sessions', '-F', '#{session_name}'])
        if success and output:
            return output.split('\n')
        return []
    
    def kill_session(self, session_name: str) -> bool:
        """Kill a tmux session"""
        success, _ = self.run_tmux_command(['kill-session', '-t', session_name])
        return success
    
    def send_interrupt(self, session_name: str) -> bool:
        """Send Ctrl+C to a session"""
        return self.send_keys(session_name, 'C-c', enter=False)
    
    def get_session_info(self, session_name: str) -> Optional[Dict[str, str]]:
        """Get detailed information about a session"""
        format_str = '#{session_name}|#{session_created}|#{session_activity}|#{session_windows}'
        success, output = self.run_tmux_command([
            'list-sessions', '-t', session_name, '-F', format_str
        ])
        if success and output:
            parts = output.split('|')
            if len(parts) == 4:
                return {
                    'name': parts[0],
                    'created': parts[1],
                    'activity': parts[2],
                    'windows': parts[3]
                }
        return None


class OpencodeAgentManager:
    """Manages Opencode agents in tmux sessions"""
    
    def __init__(self):
        self.tmux = TmuxManager()
        self.working_dir = Path(CONFIG['opencode']['working_directory'])
        self.working_dir.mkdir(parents=True, exist_ok=True)
        
        # Create logs directory for tracking sessions
        self.logs_dir = Path(__file__).parent / CONFIG['opencode']['logs_directory']
        self.logs_dir.mkdir(parents=True, exist_ok=True)
        
        self.session_prefix = CONFIG['opencode']['session_prefix']
        self.model = CONFIG['opencode']['default_model']
    
    def _generate_session_id(self, name: str = None) -> str:
        """Generate a unique session identifier"""
        timestamp = int(time.time() * 1000)
        if name:
            # Sanitize name for tmux
            safe_name = ''.join(c if c.isalnum() or c in '-_' else '_' for c in name)
            return f"{self.session_prefix}{safe_name}_{timestamp}"
        return f"{self.session_prefix}{timestamp}"
    
    def create_agent(self, task_description: str, name: str = None, 
                    custom_workdir: str = None) -> Tuple[bool, str, Optional[AgentSession]]:
        """Create a new Opencode agent in a tmux session"""
        try:
            session_id = self._generate_session_id(name)
            
            # Check max concurrent agents
            if len(ACTIVE_SESSIONS) >= CONFIG['opencode']['max_concurrent_agents']:
                return False, "Maximum concurrent agents reached", None
            
            # Set up working directory
            if custom_workdir:
                workdir = Path(custom_workdir)
            else:
                workdir = self.working_dir / session_id
            workdir.mkdir(parents=True, exist_ok=True)
            
            # Create tmux session
            if not self.tmux.create_session(session_id, str(workdir)):
                return False, f"Failed to create tmux session: {session_id}", None
            
            # Initialize Opencode in the session with qwen3:latest
            time.sleep(0.5)  # Brief pause for session to initialize
            
            # Set up the environment and start Opencode
            setup_commands = [
                f"export OPENCODE_MODEL={self.model}",
                f"export OLLAMA_MODEL={self.model}",
                "echo '=== Opencode Agent Initialized ==='",
                f"echo 'Task: {task_description}'",
                "echo '=== Ready for commands ==='",
            ]
            
            for cmd in setup_commands:
                if not self.tmux.send_keys(session_id, cmd):
                    self.tmux.kill_session(session_id)
                    return False, "Failed to initialize agent", None
                time.sleep(0.2)
            
            # Create agent session record
            agent = AgentSession(
                session_id=session_id,
                tmux_session=session_id,
                task_description=task_description,
                created_at=datetime.now().isoformat(),
                status='active',
                working_directory=str(workdir)
            )
            
            ACTIVE_SESSIONS[session_id] = asdict(agent)
            logger.info(f"Created agent: {session_id} for task: {task_description}")
            
            # Write session info to logs directory for tracking
            self._write_session_log(session_id, agent, task_description)
            
            return True, session_id, agent
            
        except Exception as e:
            logger.error(f"Error creating agent: {e}")
            return False, str(e), None
    
    def send_task(self, session_id: str, task: str) -> Tuple[bool, str]:
        """Send a task/command to an Opencode agent"""
        if session_id not in ACTIVE_SESSIONS:
            return False, "Session not found"
        
        if not self.tmux.session_exists(session_id):
            ACTIVE_SESSIONS[session_id]['status'] = 'error'
            return False, "Tmux session no longer exists"
        
        # Execute Opencode command
        opencode_cmd = f'opencode --model {self.model} "{task}"'
        if self.tmux.send_keys(session_id, opencode_cmd):
            ACTIVE_SESSIONS[session_id]['last_checked'] = datetime.now().isoformat()
            self._update_session_log(session_id, "task_sent", task[:100])
            return True, "Task sent successfully"
        
        return False, "Failed to send task"
    
    def get_output(self, session_id: str, lines: int = None) -> Tuple[bool, str]:
        """Capture output from an agent session"""
        if session_id not in ACTIVE_SESSIONS:
            return False, "Session not found"
        
        success, output = self.tmux.capture_pane(session_id, lines)
        if success:
            ACTIVE_SESSIONS[session_id]['last_output'] = output
            ACTIVE_SESSIONS[session_id]['last_checked'] = datetime.now().isoformat()
            self._write_session_output(session_id, output)
            return True, output
        
        return False, "Failed to capture output"
    
    def get_status(self, session_id: str) -> Tuple[bool, Dict[str, Any]]:
        """Get status of an agent session"""
        if session_id not in ACTIVE_SESSIONS:
            return False, {"error": "Session not found"}
        
        session_data = ACTIVE_SESSIONS[session_id]
        
        # Check if tmux session still exists
        if not self.tmux.session_exists(session_id):
            session_data['status'] = 'error'
            return True, {**session_data, "error": "Tmux session terminated"}
        
        # Get latest output snippet
        success, output = self.get_output(session_id, lines=50)
        if success:
            session_data['last_output_snippet'] = output[-500:] if len(output) > 500 else output
        
        return True, session_data
    
    def kill_agent(self, session_id: str) -> Tuple[bool, str]:
        """Terminate an agent session"""
        if session_id not in ACTIVE_SESSIONS:
            return False, "Session not found"
        
        if self.tmux.kill_session(session_id):
            ACTIVE_SESSIONS[session_id]['status'] = 'completed'
            self._update_session_log(session_id, "terminated", "Session killed")
            del ACTIVE_SESSIONS[session_id]
            logger.info(f"Killed agent: {session_id}")
            return True, "Agent terminated successfully"
        
        return False, "Failed to terminate agent"
    
    def list_agents(self) -> List[Dict[str, Any]]:
        """List all active agent sessions"""
        # Sync with actual tmux sessions
        tmux_sessions = set(self.tmux.list_sessions())
        
        # Update status for sessions that no longer exist
        for session_id in list(ACTIVE_SESSIONS.keys()):
            if session_id not in tmux_sessions:
                ACTIVE_SESSIONS[session_id]['status'] = 'error'
        
        return list(ACTIVE_SESSIONS.values())
    
    def kill_all_agents(self) -> Tuple[bool, str]:
        """Terminate all agent sessions"""
        session_ids = list(ACTIVE_SESSIONS.keys())
        killed = 0
        
        for session_id in session_ids:
            success, _ = self.kill_agent(session_id)
            if success:
                killed += 1
        
        return True, f"Terminated {killed} agent(s)"
    
    def interrupt_agent(self, session_id: str) -> Tuple[bool, str]:
        """Send interrupt signal (Ctrl+C) to agent"""
        if session_id not in ACTIVE_SESSIONS:
            return False, "Session not found"
        
        if self.tmux.send_interrupt(session_id):
            self._update_session_log(session_id, "interrupted")
            return True, "Interrupt signal sent"
        
        return False, "Failed to send interrupt"
    
    def _write_session_log(self, session_id: str, agent: AgentSession, task: str):
        """Write session tracking info to logs directory"""
        log_file = self.logs_dir / f"{session_id}.txt"
        
        content = f"""# Agent Session Log
# Created: {agent.created_at}
# Session ID: {session_id}
# Tmux Session: {agent.tmux_session}
# Working Directory: {agent.working_directory}
# Status: {agent.status}

TASK:
{task}

# To connect manually:
tmux -L opencode_orchestrator attach-session -t {session_id}
# (Press Ctrl+B then D to detach without killing)

# To view output:
tmux -L opencode_orchestrator capture-pane -t {session_id} -p

========================================
SESSION UPDATES:
========================================
"""
        log_file.write_text(content)
        logger.info(f"Created session log: {log_file}")
    
    def _update_session_log(self, session_id: str, event: str, details: str = ""):
        """Append update to session log"""
        log_file = self.logs_dir / f"{session_id}.txt"
        if not log_file.exists():
            return
        
        timestamp = datetime.now().isoformat()
        update = f"\n[{timestamp}] {event}"
        if details:
            update += f": {details}"
        
        with open(log_file, 'a') as f:
            f.write(update)
    
    def _write_session_output(self, session_id: str, output: str):
        """Write captured output to session log"""
        log_file = self.logs_dir / f"{session_id}.txt"
        if not log_file.exists():
            return
        
        timestamp = datetime.now().isoformat()
        with open(log_file, 'a') as f:
            f.write(f"\n\n[{timestamp}] OUTPUT CAPTURED:\n")
            f.write("=" * 60 + "\n")
            f.write(output)
            f.write("\n" + "=" * 60)


# Initialize the MCP server
app = Server("opencode-orchestrator")
agent_manager = OpencodeAgentManager()


@app.list_tools()
async def list_tools() -> List[Tool]:
    """Define all available tools for Claude Code"""
    return [
        Tool(
            name="create_agent_session",
            description="""Create a new Opencode agent in an isolated tmux session.
            
This spawns a new parallel agent that can work independently on a task. Use this when you want to:
- Execute multiple tasks in parallel
- Isolate work to prevent conflicts
- Delegate subtasks to specialized agents

The agent will be initialized with the qwen3:latest model via Ollama and ready to receive tasks.

Returns the session_id which you'll use to interact with this agent.""",
            inputSchema={
                "type": "object",
                "properties": {
                    "task_description": {
                        "type": "string",
                        "description": "Clear description of what this agent should work on"
                    },
                    "name": {
                        "type": "string",
                        "description": "Optional friendly name for the agent (e.g., 'frontend', 'testing', 'docs')"
                    },
                    "working_directory": {
                        "type": "string",
                        "description": "Optional custom working directory for this agent"
                    }
                },
                "required": ["task_description"]
            }
        ),
        
        Tool(
            name="send_task_to_agent",
            description="""Send a task or command to a specific Opencode agent.
            
Use this to give instructions to an agent you've already created. The agent will execute the task using Opencode with the qwen3:latest model.

Best practices:
- Be specific and clear in your task description
- Include file paths and context the agent needs
- One focused task per command
- Check agent output afterwards to verify completion""",
            inputSchema={
                "type": "object",
                "properties": {
                    "session_id": {
                        "type": "string",
                        "description": "The session_id returned from create_agent_session"
                    },
                    "task": {
                        "type": "string",
                        "description": "The task or instruction to execute"
                    }
                },
                "required": ["session_id", "task"]
            }
        ),
        
        Tool(
            name="get_agent_output",
            description="""Capture and return the current output from an agent's tmux session.
            
Use this to:
- Check what the agent has done so far
- See any errors or warnings
- Verify task completion
- Get results to aggregate with other agents' work

Returns the terminal output from the agent's session.""",
            inputSchema={
                "type": "object",
                "properties": {
                    "session_id": {
                        "type": "string",
                        "description": "The agent's session_id"
                    },
                    "lines": {
                        "type": "integer",
                        "description": "Number of lines to capture (default: 1000)"
                    }
                },
                "required": ["session_id"]
            }
        ),
        
        Tool(
            name="get_agent_status",
            description="""Get detailed status information about a specific agent.
            
Returns:
- Current status (active, idle, error, completed)
- Task description
- Working directory
- Creation time
- Last checked time
- Recent output snippet
- Session health

Use this for monitoring and debugging.""",
            inputSchema={
                "type": "object",
                "properties": {
                    "session_id": {
                        "type": "string",
                        "description": "The agent's session_id"
                    }
                },
                "required": ["session_id"]
            }
        ),
        
        Tool(
            name="list_agent_sessions",
            description="""List all active Opencode agent sessions with their status.
            
Shows you an overview of all agents you've spawned, including:
- Session IDs
- Task descriptions
- Current status
- Creation times

Use this to:
- See what agents are currently running
- Track overall progress
- Identify stuck or completed agents""",
            inputSchema={
                "type": "object",
                "properties": {},
                "required": []
            }
        ),
        
        Tool(
            name="kill_agent_session",
            description="""Terminate a specific Opencode agent session.
            
Use this when:
- Agent has completed its task
- Agent is stuck or unresponsive
- You need to free up resources
- Task is no longer needed

The agent's tmux session will be destroyed.""",
            inputSchema={
                "type": "object",
                "properties": {
                    "session_id": {
                        "type": "string",
                        "description": "The agent's session_id to terminate"
                    }
                },
                "required": ["session_id"]
            }
        ),
        
        Tool(
            name="kill_all_agent_sessions",
            description="""Terminate ALL active Opencode agent sessions at once.
            
Use this for cleanup when:
- All tasks are complete
- You need to start fresh
- Emergency stop of all agents

WARNING: This will terminate every agent session. Use with caution.""",
            inputSchema={
                "type": "object",
                "properties": {},
                "required": []
            }
        ),
        
        Tool(
            name="interrupt_agent",
            description="""Send an interrupt signal (Ctrl+C) to an agent without killing the session.
            
Use this when:
- Agent is running a long command you want to stop
- Agent appears hung
- You want to cancel current task but keep agent alive
- Need to get agent's attention

The agent session remains active after interruption.""",
            inputSchema={
                "type": "object",
                "properties": {
                    "session_id": {
                        "type": "string",
                        "description": "The agent's session_id to interrupt"
                    }
                },
                "required": ["session_id"]
            }
        ),
        
        Tool(
            name="execute_task_in_new_agent",
            description="""Create a new agent and immediately send it a task (combined operation).
            
This is a convenience tool that combines create_agent_session + send_task_to_agent in one call.

Use this when:
- You want to quickly spawn and task an agent
- You don't need to configure the agent first
- Simple delegation workflow

Returns the session_id for future reference.""",
            inputSchema={
                "type": "object",
                "properties": {
                    "task_description": {
                        "type": "string",
                        "description": "What this agent should work on"
                    },
                    "task": {
                        "type": "string",
                        "description": "The specific task/command to execute immediately"
                    },
                    "name": {
                        "type": "string",
                        "description": "Optional friendly name for the agent"
                    }
                },
                "required": ["task_description", "task"]
            }
        ),
        
        Tool(
            name="send_keys_to_agent",
            description="""Send raw keyboard input to an agent's tmux session.
            
This is a low-level tool for advanced control. You can:
- Send any text or commands
- Send special keys (Ctrl+C, Ctrl+D, etc.)
- Control whether Enter is pressed after

Use cases:
- Interactive prompts
- Special key combinations
- Fine-grained control over agent's shell""",
            inputSchema={
                "type": "object",
                "properties": {
                    "session_id": {
                        "type": "string",
                        "description": "The agent's session_id"
                    },
                    "keys": {
                        "type": "string",
                        "description": "Keys to send (use C-c for Ctrl+C, etc.)"
                    },
                    "press_enter": {
                        "type": "boolean",
                        "description": "Whether to press Enter after keys (default: true)"
                    }
                },
                "required": ["session_id", "keys"]
            }
        ),
        
        Tool(
            name="monitor_all_agents",
            description="""Get a comprehensive status overview of all active agents.
            
Returns aggregated information about:
- Total agents running
- Status breakdown (active, idle, error, completed)
- Recent activity summary
- Resource usage

Use this for:
- Overall progress monitoring
- Health checking all agents at once
- Decision making about task distribution""",
            inputSchema={
                "type": "object",
                "properties": {},
                "required": []
            }
        ),
        
        Tool(
            name="get_orchestration_guidelines",
            description="""Get best practices and guidelines for using the multi-agent orchestration system.
            
Returns strategic advice on:
- When to use parallel agents vs sequential work
- How to break down complex tasks
- Monitoring strategies
- Result aggregation patterns
- Common pitfalls to avoid

Use this when planning complex multi-agent workflows.""",
            inputSchema={
                "type": "object",
                "properties": {},
                "required": []
            }
        )
    ]


@app.call_tool()
async def call_tool(name: str, arguments: Any) -> List[TextContent]:
    """Handle tool execution"""
    
    try:
        if name == "create_agent_session":
            task_desc = arguments["task_description"]
            name_arg = arguments.get("name")
            workdir = arguments.get("working_directory")
            
            success, result, agent = agent_manager.create_agent(task_desc, name_arg, workdir)
            
            if success:
                return [TextContent(
                    type="text",
                    text=json.dumps({
                        "success": True,
                        "session_id": result,
                        "message": f"Agent created successfully: {result}",
                        "agent": asdict(agent) if agent else None
                    }, indent=2)
                )]
            else:
                return [TextContent(
                    type="text",
                    text=json.dumps({
                        "success": False,
                        "error": result
                    }, indent=2)
                )]
        
        elif name == "send_task_to_agent":
            session_id = arguments["session_id"]
            task = arguments["task"]
            
            success, message = agent_manager.send_task(session_id, task)
            
            return [TextContent(
                type="text",
                text=json.dumps({
                    "success": success,
                    "message": message
                }, indent=2)
            )]
        
        elif name == "get_agent_output":
            session_id = arguments["session_id"]
            lines = arguments.get("lines")
            
            success, output = agent_manager.get_output(session_id, lines)
            
            return [TextContent(
                type="text",
                text=json.dumps({
                    "success": success,
                    "output": output if success else None,
                    "error": output if not success else None
                }, indent=2)
            )]
        
        elif name == "get_agent_status":
            session_id = arguments["session_id"]
            
            success, status = agent_manager.get_status(session_id)
            
            return [TextContent(
                type="text",
                text=json.dumps({
                    "success": success,
                    "status": status
                }, indent=2)
            )]
        
        elif name == "list_agent_sessions":
            agents = agent_manager.list_agents()
            
            return [TextContent(
                type="text",
                text=json.dumps({
                    "success": True,
                    "count": len(agents),
                    "agents": agents
                }, indent=2)
            )]
        
        elif name == "kill_agent_session":
            session_id = arguments["session_id"]
            
            success, message = agent_manager.kill_agent(session_id)
            
            return [TextContent(
                type="text",
                text=json.dumps({
                    "success": success,
                    "message": message
                }, indent=2)
            )]
        
        elif name == "kill_all_agent_sessions":
            success, message = agent_manager.kill_all_agents()
            
            return [TextContent(
                type="text",
                text=json.dumps({
                    "success": success,
                    "message": message
                }, indent=2)
            )]
        
        elif name == "interrupt_agent":
            session_id = arguments["session_id"]
            
            success, message = agent_manager.interrupt_agent(session_id)
            
            return [TextContent(
                type="text",
                text=json.dumps({
                    "success": success,
                    "message": message
                }, indent=2)
            )]
        
        elif name == "execute_task_in_new_agent":
            task_desc = arguments["task_description"]
            task = arguments["task"]
            name_arg = arguments.get("name")
            
            # Create agent
            success, session_id, agent = agent_manager.create_agent(task_desc, name_arg)
            
            if not success:
                return [TextContent(
                    type="text",
                    text=json.dumps({
                        "success": False,
                        "error": session_id
                    }, indent=2)
                )]
            
            # Send task
            time.sleep(1)  # Brief pause for agent to initialize
            success, message = agent_manager.send_task(session_id, task)
            
            return [TextContent(
                type="text",
                text=json.dumps({
                    "success": True,
                    "session_id": session_id,
                    "message": f"Agent created and task sent: {message}"
                }, indent=2)
            )]
        
        elif name == "send_keys_to_agent":
            session_id = arguments["session_id"]
            keys = arguments["keys"]
            press_enter = arguments.get("press_enter", True)
            
            if session_id not in ACTIVE_SESSIONS:
                return [TextContent(
                    type="text",
                    text=json.dumps({
                        "success": False,
                        "error": "Session not found"
                    }, indent=2)
                )]
            
            tmux = TmuxManager()
            success = tmux.send_keys(session_id, keys, enter=press_enter)
            
            return [TextContent(
                type="text",
                text=json.dumps({
                    "success": success,
                    "message": "Keys sent" if success else "Failed to send keys"
                }, indent=2)
            )]
        
        elif name == "monitor_all_agents":
            agents = agent_manager.list_agents()
            
            status_counts = {}
            for agent in agents:
                status = agent['status']
                status_counts[status] = status_counts.get(status, 0) + 1
            
            recent_activity = []
            for agent in agents[:5]:  # Last 5 agents
                recent_activity.append({
                    "session_id": agent['session_id'],
                    "status": agent['status'],
                    "task": agent['task_description'][:50] + "..." if len(agent['task_description']) > 50 else agent['task_description']
                })
            
            return [TextContent(
                type="text",
                text=json.dumps({
                    "success": True,
                    "summary": {
                        "total_agents": len(agents),
                        "status_breakdown": status_counts,
                        "max_concurrent": CONFIG['opencode']['max_concurrent_agents'],
                        "capacity_remaining": CONFIG['opencode']['max_concurrent_agents'] - len(agents)
                    },
                    "recent_activity": recent_activity
                }, indent=2)
            )]
        
        elif name == "get_orchestration_guidelines":
            guidelines = {
                "system_prompts": CONFIG['system_prompts'],
                "best_practices": {
                    "task_delegation": [
                        "Break complex tasks into independent subtasks",
                        "Assign one clear responsibility per agent",
                        "Ensure tasks don't conflict (e.g., editing same files)",
                        "Consider task dependencies - some must complete before others"
                    ],
                    "monitoring": [
                        "Check agent status every 30-60 seconds",
                        "Review outputs for progress indicators",
                        "Look for error messages or warnings",
                        "Identify completion signals or idle agents"
                    ],
                    "result_aggregation": [
                        "Collect all agent outputs systematically",
                        "Review for consistency and conflicts",
                        "Test integration of parallel work",
                        "Document any manual merge decisions"
                    ],
                    "resource_management": [
                        f"Respect max concurrent agents limit ({CONFIG['opencode']['max_concurrent_agents']})",
                        "Clean up completed agents promptly",
                        "Reuse sessions when appropriate",
                        "Monitor system resources"
                    ]
                },
                "when_to_parallelize": [
                    "Multiple independent components need work",
                    "Parallel execution significantly speeds delivery",
                    "Tasks can be isolated without conflicts",
                    "Sufficient resources available"
                ],
                "when_not_to_parallelize": [
                    "Tasks have strong dependencies",
                    "Single file needs sequential edits",
                    "Overhead exceeds benefit for simple tasks",
                    "Risk of merge conflicts too high"
                ],
                "example_workflows": {
                    "parallel_features": "Create separate agents for frontend, backend, tests, docs",
                    "parallel_testing": "Distribute test suites across agents",
                    "parallel_analysis": "Analyze different modules simultaneously",
                    "parallel_refactoring": "Refactor independent components in parallel"
                }
            }
            
            return [TextContent(
                type="text",
                text=json.dumps(guidelines, indent=2)
            )]
        
        else:
            return [TextContent(
                type="text",
                text=json.dumps({
                    "success": False,
                    "error": f"Unknown tool: {name}"
                }, indent=2)
            )]
    
    except Exception as e:
        logger.error(f"Error executing tool {name}: {e}", exc_info=True)
        return [TextContent(
            type="text",
            text=json.dumps({
                "success": False,
                "error": str(e)
            }, indent=2)
        )]


async def main():
    """Run the MCP server"""
    logger.info("Starting Opencode Orchestrator MCP Server")
    logger.info(f"Configuration loaded from: {CONFIG_PATH}")
    logger.info(f"Working directory: {CONFIG['opencode']['working_directory']}")
    logger.info(f"Max concurrent agents: {CONFIG['opencode']['max_concurrent_agents']}")
    logger.info(f"Using Ollama model: {CONFIG['ollama']['model']}")
    
    async with stdio_server() as (read_stream, write_stream):
        await app.run(read_stream, write_stream, app.create_initialization_options())


if __name__ == "__main__":
    asyncio.run(main())

