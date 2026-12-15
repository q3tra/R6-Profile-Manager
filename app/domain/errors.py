class DomainError(Exception):
    """Erreur métier dont le message est destiné à l'utilisateur."""


class ValidationError(DomainError):
    def __init__(self, messages: list[str]) -> None:
        self.messages = list(messages)
        super().__init__("\n".join(self.messages))


class NotFoundError(DomainError):
    pass
