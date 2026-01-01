class DomainError(Exception):
    pass

class NotFound(DomainError):
    pass

class InsufficientFunds(DomainError):
    pass

class ValidationError(DomainError):
    pass

class CreditDenied(DomainError):
    pass
