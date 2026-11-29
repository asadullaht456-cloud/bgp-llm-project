import requests
import json

def get_windows_host_ip():
    return "127.0.0.1"

def generate_scenario(model="qwen2.5-coder:3b"):
    url = f"http://{get_windows_host_ip()}:11434/api/generate"
    
    # Define the strict schema and context required by the methodology
    system_prompt = """You are a network routing expert. You must respond ONLY with a valid JSON object matching this exact schema:
    {
      "fault_class": "F1|F2|F3|benign",
      "router": "r1|r2|r3",
      "config_change": "<bounded FRR config lines>",
      "claimed_effect": "<one sentence>",
      "expected_observations": {
        "command": "show bgp summary",
        "expected": "session down"
      }
    }"""

    user_prompt = """{
  "fault_class": "F1",
  "router": "r2",
  "config_change": "router bgp 200\n no neighbor 192.168.1.1 remote-as 100\n neighbor 192.168.1.1 remote-as 999\nexit",
  "claimed_effect": "Neighbor ASN mismatch causing the BGP session to fail establishment.",
  "expected_observations": {
    "command": "show bgp summary",
    "expected": "session r1 down"
  }
}"""

    payload = {
        "model": model,
        "prompt": f"{system_prompt}\n\n{user_prompt}",
        "stream": False,
        "format": "json"  # Forces the API to strictly validate output as JSON
    }
    
    print(f"Requesting JSON scenario from Ollama...")
    
    try:
        response = requests.post(url, json=payload, timeout=120)
        response.raise_for_status()
        
        raw_text = response.json().get("response", "")
        
        # Explicitly parse the string into a Python dictionary
        parsed_json = json.loads(raw_text)
        return parsed_json
        
    except requests.exceptions.RequestException as e:
        return {"error": f"Network Error: {e}"}
    except json.JSONDecodeError:
        return {"error": "JSON Parsing Error", "raw_output": raw_text}

if __name__ == "__main__":
    print("Testing structured JSON generation...")
    result = generate_scenario(model="qwen2.5-coder:3b")
    
    print("\n--- Parsed JSON Output ---")
    print(json.dumps(result, indent=2))
