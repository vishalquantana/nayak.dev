#!/usr/bin/env python3
"""
Simple test script to demonstrate the Nayak MVP system.
This simulates Gemini CLI output by sending test messages to the hub.
"""

import requests
import time
import json

HUB = "http://localhost:8081"
SESSION = "dev"

def send_message(msg_type, line):
    """Send a message to the hub"""
    try:
        response = requests.post(
            f"{HUB}/ingest/{SESSION}",
            json={"type": msg_type, "line": line},
            timeout=2
        )
        print(f"Sent {msg_type}: {line}")
        return response.status_code == 200
    except Exception as e:
        print(f"Error sending message: {e}")
        return False

def main():
    print("Starting Nayak MVP Demo...")
    print("Make sure the hub is running and the web viewer is open!")
    print("\nSending test messages to simulate Gemini CLI output...\n")
    
    # Simulate a conversation
    messages = [
        ("stdout", "Welcome to Gemini CLI!"),
        ("stdout", "How can I help you today?"),
        ("stdin", "What is the capital of France?"),
        ("stdout", "The capital of France is Paris."),
        ("stdout", "Paris is located in the north-central part of France."),
        ("stdin", "Tell me about Python programming"),
        ("stdout", "Python is a high-level programming language."),
        ("stdout", "It's known for its simplicity and readability."),
        ("stdout", "Python is widely used in web development, data science, and AI."),
        ("stdin", "Thank you!"),
        ("stdout", "You're welcome! Feel free to ask more questions.")
    ]
    
    for msg_type, line in messages:
        if send_message(msg_type, line):
            time.sleep(1.5)  # Pause between messages
        else:
            print("Failed to send message, stopping demo.")
            break
    
    print("\nDemo completed! Check the web viewer to see the messages.")

if __name__ == "__main__":
    main()