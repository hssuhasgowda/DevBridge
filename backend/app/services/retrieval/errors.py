class SearchError(Exception):
    """A retrieval failure that is safe to show to a client.

    ``code`` is stable and machine-readable; ``message`` is fixed text that
    never contains query content, model output or backend error details.
    """

    code = "search_error"
    message = "The search could not be completed."

    def __init__(self) -> None:
        super().__init__(self.message)


class SearchBusyError(SearchError):
    code = "search_busy"
    message = "The server is handling the maximum number of searches."


class SearchTimeoutError(SearchError):
    code = "search_timeout"
    message = "The search exceeded its time limit."


class RetrievalUnavailableError(SearchError):
    code = "retrieval_unavailable"
    message = "Search is temporarily unavailable."


class RerankFailedError(SearchError):
    code = "rerank_failed"
    message = "Reranking could not be completed."
