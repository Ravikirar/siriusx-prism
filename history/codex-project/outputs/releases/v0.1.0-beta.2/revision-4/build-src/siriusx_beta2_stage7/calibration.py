"""Fixed Stage 7 refusal code for the qualified gateway."""
class Stop(ValueError):
    def __init__(self, code):
        self.code = code
        super().__init__(code)
