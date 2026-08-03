import time
import sys
import os
from dotenv import load_dotenv
sys.stdout.reconfigure(encoding='utf-8')
from vision_agent import vision_agent

def main():
    goal = "Open network settings and start troubleshooting"
    print(f"Starting test with goal: '{goal}'")
    vision_agent.start(goal=goal)
    
    start_time = time.time()
    last_log_count = 0
    
    while vision_agent.running:
        status = vision_agent.get_status()
        logs = status["log"]
        if len(logs) > last_log_count:
            for log in logs[last_log_count:]:
                print(log.encode('utf-8', errors='replace').decode('utf-8'), flush=True)
            last_log_count = len(logs)
            
        time.sleep(1)
        
        # Timeout after 60 seconds
        if time.time() - start_time > 60:
            print("Test timed out after 60 seconds.")
            vision_agent.stop()
            break
            
    print("\n--- Test Completed ---")

if __name__ == "__main__":
    main()
