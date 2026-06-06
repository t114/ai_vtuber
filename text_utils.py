import re
import random

def check_for_question(comment):
    """コメントが疑問文（〇〇って何？や〇〇について教えて等）であるかを判定し、
    キーワード（〇〇）を抽出して返す。疑問文でなければ (None, None) を返す。
    """
    comment_clean = comment.strip()
    
    # 1. パターンマッチによる抽出
    patterns = [
        r'^(.+?)(?:とは|って何|ってなに|ってどういうこと|ってどんな|について(?:教えて|説明して|解説して|語って))',
        r'^(.+?)(?:を(?:教えて|説明して|解説して))'
    ]
    for pat in patterns:
        match = re.search(pat, comment_clean)
        if match:
            keyword = match.group(1).strip()
            keyword = re.sub(r'[\"\'「」『』【】\[\]]', '', keyword)
            if keyword and len(keyword) < 30:
                return 'what_is', keyword
                
    # 2. 末尾が「？」で終わるシンプルな質問の処理
    if comment_clean.endswith(('？', '?')):
        keyword_match = re.search(r'^([^！？\?？\s，,．\.。、]{2,15})[？\?]$', comment_clean)
        if keyword_match:
            keyword = keyword_match.group(1).strip()
            keyword = re.sub(r'[\"\'「」『』【】\[\]]', '', keyword)
            if keyword:
                return 'simple_q', keyword
                
    return None, None

def extract_emotion(text):
    """テキストから感情タグ [emotion] または 【emotion】 を抽出し、
    (emotion, clean_text) のタプルを返す。
    タグが複数ある場合は最初に見つかった有効なものを採用し、
    テキストからはすべてのタグと余分なカッコを除去する。
    """
    if not text:
        return "neutral", ""
        
    original_text = text.strip()
    
    # 感情キーと表記揺れの日本語マッピング
    emotion_map = {
        # 特殊
        "gonyogonyo": "gonyogonyo",
        "ごにょごにょ": "gonyogonyo",
        "cat_mouth": "cat_mouth",
        "exclamation": "exclamation",
        "surprised": "surprised",
        "surprise": "surprised",
        "びっくり": "surprised",
        "neutral": "neutral",
        "default": "neutral",
        "デフォルト": "neutral",
        "通常": "neutral",
        "普通": "neutral",
        "kukkoro": "kukkoro",
        "くっころ": "kukkoro",
        "jitome": "jitome",
        "ジト目": "jitome",
        "perori": "perori",
        "ぺろり": "perori",
        "blush": "blush",
        "照れ": "blush",
        "heart": "heart",
        "ハート": "heart",
        "sweat": "sweat",
        "冷や汗": "sweat",
        "焦り": "sweat",
        "sleep": "sleep",
        "sleepy": "sleep",
        "眠い": "sleep",
        "ねむい": "sleep",
        "happy": "happy",
        "star": "star",
        "note": "note",
        "音符": "note",
        "pale": "pale",
        "青ざめる": "pale",
        "青ざめ": "pale",
        "wink": "wink",
        "ウィンク": "wink",
        "zzz": "zzz",
        
        # 怒り系
        "angry2": "angry2",
        "anger2": "angry2",
        "激怒2": "angry2",
        "怒り2": "angry2",
        "angry": "angry",
        "anger": "angry",
        "ぷんぷん": "angry",
        "怒り": "angry",
        "激怒": "angry2",
        "おこ": "angry",
        
        # 悲しみ系
        "sadness": "sad",
        "かなしみ": "sad",
        "悲しみ": "sad",
        "悲しい": "sad",
        "sad": "sad",
        
        # 喜び系
        "嬉しい": "joy",
        "楽しい": "joy",
        "喜び": "joy",
        "喜ぶ": "joy",
        "joy": "joy",
        
        # 疑問・感嘆
        "question": "question",
        "疑問": "question",
        "感嘆": "exclamation",
        "驚き": "surprised",
        "星": "star",
        "？": "question",
        "?": "question",
        "！": "exclamation",
        "!": "exclamation",
        
        # 英語表記揺れの追加マッピング
        "wit": "wink",
        "witty": "wink",
        "smile": "happy",
        "giggle": "happy",
        "laugh": "joy",
        "sigh": "sad",
        "cry": "sad",
        "think": "question",
        "wonder": "question",
        "gasp": "surprised",
        "panic": "sweat",
        "embarrassed": "blush",
    }
    
    clean_text = original_text
    detected_emotion = None
    
    # 1. 先頭にあるタグ（[wit]など、未登録でも含む）の処理
    # カギカッコやクォーテーションの直後にある場合も含めてマッチさせる
    match = re.match(r"^[「“\"']?(\[([^\]]+)\]|【([^】]+)】)", original_text)
    if match:
        full_tag = match.group(1)
        tag_content = (match.group(2) or match.group(3)).strip().lower()
        
        # 先頭のタグはたとえ未登録のものであっても一旦除去する
        clean_text = clean_text.replace(full_tag, "", 1)
        
        # 感情キーにマッチするか探索
        sorted_keys = sorted(emotion_map.keys(), key=len, reverse=True)
        for key in sorted_keys:
            if key in tag_content:
                detected_emotion = emotion_map[key]
                break
                
    # 2. その他すべての感情タグの処理（テキスト中の有効なタグを除去）
    tag_pattern = r"\[([^\]]+)\]|【([^】]+)】"
    found_tags = re.findall(tag_pattern, clean_text)
    if found_tags:
        sorted_keys = sorted(emotion_map.keys(), key=len, reverse=True)
        for tag_tuple in found_tags:
            tag_content = (tag_tuple[0] or tag_tuple[1]).lower()
            tag_emotion = None
            for key in sorted_keys:
                if key in tag_content:
                    tag_emotion = emotion_map[key]
                    break
            
            # 有効な感情が検出されたタグのみを除去する（[Linux]などの一般括弧を残す）
            if tag_emotion:
                if not detected_emotion:
                    detected_emotion = tag_emotion
                full_tag = f"[{tag_tuple[0]}]" if tag_tuple[0] else f"【{tag_tuple[1]}】"
                clean_text = clean_text.replace(full_tag, "")
                
    clean_text = clean_text.strip()
        
    # 前後のカギカッコ 「 」 やダブルクォーテーション " ' などを剥ぎ取る
    for _ in range(5):
        clean_text_stripped = clean_text.strip()
        if (clean_text_stripped.startswith("「") and clean_text_stripped.endswith("」")) or \
           (clean_text_stripped.startswith("“") and clean_text_stripped.endswith("”")) or \
           (clean_text_stripped.startswith('"') and clean_text_stripped.endswith('"')) or \
           (clean_text_stripped.startswith("'") and clean_text_stripped.endswith("'")):
            clean_text = clean_text_stripped[1:-1].strip()
        else:
            clean_text = clean_text_stripped
            break
            
    # 感情が検出されなかった場合は、綺麗にしたテキストを元に analyze_emotion で判定
    if not detected_emotion:
        detected_emotion = analyze_emotion(clean_text)
        
    return detected_emotion, clean_text

def analyze_emotion(text):
    """テキストの内容から、るりちゃんの表情（emotion）を簡易的に判定する。
    戻り値: 登録されている感情キーのいずれか
    """
    text = text.lower()
    
    # 青ざめる (pale) - 深刻なエラーなど
    if any(k in text for k in ["パケットロス", "致命的", "物理破壊", "絶望", "ショート", "壊れ"]):
        return "pale"
    # 焦り・冷や汗 (sweat)
    elif any(k in text for k in ["焦", "冷や汗", "やばい", "ヤバい", "まずい", "マズい"]):
        return "sweat"
    # 激しい怒り (angry2)
    elif any(k in text for k in ["ふざけるな", "いい加減にしろ", "ふざけんな", "激怒"]):
        return "angry2"
    # 怒り (angry)
    elif any(k in text for k in ["うるさい", "うるさーい", "バカ", "おこ", "ふざけ", "生意気", "うるせえ", "うるさ", "怒る"]):
        return "angry"
    # 哀しみ・困惑・バグ (sad)
    elif any(k in text for k in ["悲しい", "寂しい", "困る", "バグる", "オーバーヒート", "メモリ不足", "エラー", "失敗", "バグ", "悲し"]):
        return "sad"
    # 照れ (blush)
    elif any(k in text for k in ["可愛い", "かわいい", "好き", "デレ", "照れ", "恥ずかしい"]):
        return "blush"
    # ジト目 (jitome)
    elif any(k in text for k in ["低スペック", "ハゲ", "雑魚", "ざこ", "あきれた", "お前ら"]):
        return "jitome"
    # 眠気 (sleep / zzz)
    elif any(k in text for k in ["眠い", "ねむい", "寝る", "おやすみ", "だるい"]):
        return "sleep"
    # 喜び・笑顔 (joy / happy / note)
    elif any(k in text for k in ["やった", "わーい", "笑", "w", "おいしい", "スペック", "最強", "最高"]):
        return "happy"
    elif any(k in text for k in ["嬉しい", "楽しい", "喜び", "喜ぶ"]):
        return "joy"
    elif any(k in text for k in ["音符", "歌う", "ルンルン"]):
        return "note"
    # 驚き・疑問 (question / exclamation / surprised)
    elif any(k in text for k in ["えっ", "おっ", "びっくり", "驚き", "なんだって", "！？", "!?"]):
        return "surprised"
    elif any(k in text for k in ["マジで", "マジか", "本当", "ほんと", "どういうこと", "何で", "なぜ"]):
        return "question"
    elif "？" in text or "?" in text:
        return "question"
        
    return "neutral"

def get_bridge_phrase():
    """コメント割り込みから一人語り（ラジオ）に戻る際の、るりらしい自然な接続フレーズをランダムに返す"""
    phrases = [
        "それはそれとして、さっきのニュースの続きだけどさ、",
        "まったくお前らと喋ってるとバグりそうだし！んで、さっきの話の続きだけど、",
        "あーもう話逸れちゃったじゃん！どこまで話したっけ？そうそう、",
        "ま、お前らの相手はこれくらいにして、さっきの話に戻るけどさ、",
        "んで、さっきのニュースの続きだけど、",
        "それはそうと、さっきのテックニュースの続きがあってさ、",
        "お前らと喋るのも楽しいけど、さっきの話題に戻すよ？ ",
        "ふん、お前らにはまだこの話は難しかったかな？さて、さっきの話だけどさ、"
    ]
    return random.choice(phrases)
