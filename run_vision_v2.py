import os
from vision_agent import vision_agent

if __name__ == "__main__":
    print("\n--- Vision Agent V2 CLI ---")
    
    # Test 1
    vision_agent.start("Open Firefox and compose email", block=True)
    
    print("\n---------------------------\n")
    
    # Test 2
    vision_agent.start("Open WiFi and connect to KL University", block=True)
