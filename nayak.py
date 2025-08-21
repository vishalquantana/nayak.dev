#!/usr/bin/env python3
"""
Nayak CLI Wrapper

Usage: python nayak.py <command> [args...]
Example: python nayak.py gemini
         python nayak.py python -i

This wrapper spawns the target command in a PTY and forwards all I/O
to the Nayak hub server for real-time web viewing.
"""

import sys
import os
import pty
import select
import subprocess
import threading
import requests
import json
import argparse
import signal
from typing import Optional

class NayakWrapper:
    def __init__(self, hub_url: str = "http://localhost:8081", session_id: str = "dev"):
        self.hub_url = hub_url
        self.session_id = session_id
        self.master_fd: Optional[int] = None
        self.child_pid: Optional[int] = None
        self.running = True
        
    def send_to_hub(self, msg_type: str, line: str):
        """Send message to hub server"""
        try:
            payload = {"type": msg_type, "line": line}
            response = requests.post(
                f"{self.hub_url}/ingest/{self.session_id}",
                json=payload,
                timeout=1
            )
            return response.status_code == 200
        except Exception as e:
            print(f"Failed to send to hub: {e}", file=sys.stderr)
            return False
    
    def read_from_pty(self):
        """Read output from PTY and forward to hub"""
        while self.running and self.master_fd is not None:
            try:
                ready, _, _ = select.select([self.master_fd], [], [], 0.1)
                if ready:
                    try:
                        data = os.read(self.master_fd, 1024)
                        if data:
                            text = data.decode('utf-8', errors='replace')
                            # Send each line to hub
                            for line in text.splitlines(keepends=True):
                                if line.strip():  # Skip empty lines
                                    self.send_to_hub("stdout", line.rstrip('\n\r'))
                            # Also write to our own stdout
                            sys.stdout.write(text)
                            sys.stdout.flush()
                    except OSError:
                        break
            except Exception as e:
                print(f"Error reading from PTY: {e}", file=sys.stderr)
                break
    
    def write_to_pty(self, data: bytes):
        """Write data to PTY and forward to hub"""
        if self.master_fd is not None:
            try:
                os.write(self.master_fd, data)
                # Forward stdin to hub
                text = data.decode('utf-8', errors='replace')
                if text.strip():
                    self.send_to_hub("stdin", text.rstrip('\n\r'))
            except OSError as e:
                print(f"Error writing to PTY: {e}", file=sys.stderr)
    
    def handle_stdin(self):
        """Handle stdin and forward to PTY"""
        while self.running:
            try:
                ready, _, _ = select.select([sys.stdin], [], [], 0.1)
                if ready:
                    data = sys.stdin.read(1)
                    if data:
                        self.write_to_pty(data.encode('utf-8'))
                    else:
                        break
            except Exception as e:
                print(f"Error handling stdin: {e}", file=sys.stderr)
                break
    
    def cleanup(self):
        """Clean up resources"""
        self.running = False
        if self.master_fd is not None:
            try:
                os.close(self.master_fd)
            except:
                pass
        if self.child_pid is not None:
            try:
                os.kill(self.child_pid, signal.SIGTERM)
                os.waitpid(self.child_pid, 0)
            except:
                pass
    
    def run_command(self, command_args: list):
        """Run command in PTY with I/O forwarding"""
        try:
            # Send startup message
            self.send_to_hub("stdout", f"🚀 Nayak: Starting '{' '.join(command_args)}'")
            
            # Spawn command in PTY
            self.child_pid, self.master_fd = pty.fork()
            
            if self.child_pid == 0:
                # Child process - exec the target command
                try:
                    os.execvp(command_args[0], command_args)
                except FileNotFoundError:
                    print(f"Command not found: {command_args[0]}", file=sys.stderr)
                    sys.exit(1)
            else:
                # Parent process - handle I/O forwarding
                # Start threads for reading PTY output and handling stdin
                pty_reader = threading.Thread(target=self.read_from_pty, daemon=True)
                stdin_handler = threading.Thread(target=self.handle_stdin, daemon=True)
                
                pty_reader.start()
                stdin_handler.start()
                
                # Wait for child process to complete
                try:
                    _, status = os.waitpid(self.child_pid, 0)
                    exit_code = os.WEXITSTATUS(status) if os.WIFEXITED(status) else 1
                    self.send_to_hub("stdout", f"🏁 Nayak: Process exited with code {exit_code}")
                    return exit_code
                except KeyboardInterrupt:
                    self.send_to_hub("stdout", "🛑 Nayak: Interrupted by user")
                    return 130
                finally:
                    self.cleanup()
                    
        except Exception as e:
            print(f"Error running command: {e}", file=sys.stderr)
            self.send_to_hub("stdout", f"❌ Nayak: Error - {e}")
            return 1

def main():
    parser = argparse.ArgumentParser(
        description="Nayak CLI Wrapper - Run commands with web streaming",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""Examples:
  python nayak.py gemini
  python nayak.py python -i
  python nayak.py --hub http://localhost:8081 --session mysession gemini"""
    )
    
    parser.add_argument('--hub', default='http://localhost:8081',
                       help='Hub server URL (default: http://localhost:8081)')
    parser.add_argument('--session', default='dev',
                       help='Session ID (default: dev)')
    parser.add_argument('command', nargs='+',
                       help='Command and arguments to run')
    
    # Check if -- separator is used to separate nayak args from command args
    if '--' in sys.argv:
        separator_idx = sys.argv.index('--')
        nayak_args = sys.argv[1:separator_idx]
        command_args = sys.argv[separator_idx + 1:]
        
        # If no command args after --, show error
        if not command_args:
            parser.error("No command specified after '--'")
            
        # Parse nayak args (if any) and set command
        if nayak_args:
            args = parser.parse_args(nayak_args + ['dummy'])  # Add dummy command for parsing
        else:
            args = parser.parse_args(['dummy'])  # Add dummy command for parsing
        args.command = command_args
    else:
        # Use parse_known_args to handle command arguments that might look like flags
        args, unknown = parser.parse_known_args()
        
        # If we have unknown args, they're part of the command
        if unknown:
            args.command.extend(unknown)
    
    # Test hub connectivity
    try:
        response = requests.get(f"{args.hub}/", timeout=2)
        if response.status_code != 200:
            print(f"Warning: Hub server at {args.hub} returned status {response.status_code}", file=sys.stderr)
    except Exception as e:
        print(f"Warning: Cannot connect to hub server at {args.hub}: {e}", file=sys.stderr)
        print("Continuing anyway...", file=sys.stderr)
    
    # Create wrapper and run command
    wrapper = NayakWrapper(hub_url=args.hub, session_id=args.session)
    
    # Handle signals for clean shutdown
    def signal_handler(signum, frame):
        wrapper.cleanup()
        sys.exit(130)
    
    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)
    
    try:
        exit_code = wrapper.run_command(args.command)
        sys.exit(exit_code)
    except KeyboardInterrupt:
        wrapper.cleanup()
        sys.exit(130)

if __name__ == "__main__":
    main()