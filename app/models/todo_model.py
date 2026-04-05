# Todo model

class TodoItem:
    def __init__(self, id: int, text: str, done: bool = False):
        self.id   = id
        self.text = text
        self.done = done
