"""Domain exceptions."""


class AuditorException(Exception):
    """Base exception for AI Invoice Auditor."""
    pass


class ExtractionError(AuditorException):
    """Error during document extraction or OCR."""
    pass


class DuplicateInvoiceError(AuditorException):
    """Invoice has already been processed based on SHA-256 checksum."""
    pass


class ValidationError(AuditorException):
    """Error during deterministic or business validation."""
    pass


class A2AError(AuditorException):
    """Error communicating with an A2A agent."""
    pass


class MCPError(AuditorException):
    """Error discovering or executing an MCP tool."""
    pass


class LiteLLMError(AuditorException):
    """Error from the LiteLLM gateway."""
    pass


class GuardrailViolationError(AuditorException):
    """Input or output rejected by RAI Guardrails."""
    def __init__(self, message: str, category: str = "general", action: str = "BLOCK"):
        super().__init__(message)
        self.category = category
        self.action = action
