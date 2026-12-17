class AnswerError(Exception):
    """A conversation or answer failure that is safe to show to a client."""

    code = "answer_error"
    message = "The question could not be answered."

    def __init__(self) -> None:
        super().__init__(self.message)


class ProjectNotFoundError(AnswerError):
    code = "project_not_found"
    message = "The project was not found."


class ConversationNotFoundError(AnswerError):
    code = "conversation_not_found"
    message = "The conversation was not found in this project."


class ConversationFullError(AnswerError):
    code = "conversation_full"
    message = "The conversation reached its message limit. Start a new one."
