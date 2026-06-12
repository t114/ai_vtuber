import queue

comment_queue = queue.Queue()
chat_history = []
glasses_on = False


def add_to_history(role, content):
    """会話履歴を追加する。最大10発言（5往復）に制御"""
    chat_history.append({"role": role, "content": content})
    if len(chat_history) > 10:
        chat_history.pop(0)
