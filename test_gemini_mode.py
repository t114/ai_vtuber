import os
import sys
import json
import shared_state
import llm
import overlay
import unity_osc
from mediator_config import config

def test_expression_glasses_mode():
    print("=== Gemini Mode (Expression Control) Test ===")
    
    # 1. 初期状態
    shared_state.glasses_on = False
    print(f"Initial shared_state.glasses_on: {shared_state.glasses_on}")
    
    # 2. VTS Expression 設定確認
    gemini_config = config.get("gemini", {}) or {}
    vts_expr = gemini_config.get("glasses_vts_expression", "glasses.exp3.json")
    osc_on = gemini_config.get("glasses_osc_on_expression", "glasses_on")
    osc_off = gemini_config.get("glasses_osc_off_expression", "glasses_off")
    print(f"Config - VTS Glasses Expression: {vts_expr}")
    print(f"Config - Unity OSC Glasses ON Expression: {osc_on}")
    print(f"Config - Unity OSC Glasses OFF Expression: {osc_off}")
    
    # 3. メガネON状態でのルーティング・フォールバック検証
    print("\n--- Test 1: Gemini Mode Switch and Fallback ---")
    shared_state.glasses_on = True
    api_key = llm.get_gemini_api_key()
    print(f"Gemini API Key configured: {'YES' if api_key else 'NO (Will fallback)'}")
    
    try:
        res = llm.generate_comment_reply("テスター", "こんにちは！")
        print(f"LLM Call Success! Reply: {res}")
    except Exception as e:
        print(f"LLM Routing/Fallback test (Ollama must succeed if key missing): {e}")

    # 4. overlay.py の update_obs_overlay() 時のJSON出力検証
    print("\n--- Test 2: Status JSON glasses_on Verification ---")
    # update_obs_overlay を呼び出して json を更新
    overlay.update_obs_overlay(mode="chat", ruri_msg="テスト中だし！", user_name="テスター", user_comment="/test")
    
    # jsonファイルを読み込んで、glasses_on が存在し True であるか確認する
    if os.path.exists("ruri_status.json"):
        with open("ruri_status.json", "r", encoding="utf-8") as f:
            status = json.load(f)
            print(f"ruri_status.json -> glasses_on: {status.get('glasses_on')}")
            assert status.get("glasses_on") == True, "glasses_on should be True in status JSON"
    else:
        print("[ERROR] ruri_status.json not found!")
        sys.exit(1)

    # 5. メガネOFFにして再検証
    shared_state.glasses_on = False
    overlay.update_obs_overlay(mode="chat", ruri_msg="メガネ外したし！", user_name="テスター", user_comment="/test")
    with open("ruri_status.json", "r", encoding="utf-8") as f:
        status = json.load(f)
        print(f"ruri_status.json -> glasses_on: {status.get('glasses_on')}")
        assert status.get("glasses_on") == False, "glasses_on should be False in status JSON"
        
    # 6. Unity OSC送信関数のダミーテスト (enabled = False状態での安全動作確認)
    print("\n--- Test 3: Unity OSC Glasses Output function call ---")
    try:
        unity_osc.send_unity_glasses(True)
        unity_osc.send_unity_glasses(False)
        print("send_unity_glasses call succeeded (worked safely under configuration)")
    except Exception as e:
        print(f"[ERROR] send_unity_glasses test failed: {e}")
        sys.exit(1)

    print("\n=== Test Completed Successfully! ===")

if __name__ == "__main__":
    test_expression_glasses_mode()
