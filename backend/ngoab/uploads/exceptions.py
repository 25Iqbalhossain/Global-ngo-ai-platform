class UploadProcessingError(Exception):
    """Base error for upload validation and processing failures."""

    status_code = 400

    def __init__(self, detail: str):
        super().__init__(detail)
        self.detail = detail


class UploadValidationError(UploadProcessingError):
    """Raised when the upload request is invalid."""


class UploadConflictError(UploadProcessingError):
    """Raised when an upload conflicts with an existing stored document."""

    status_code = 409
