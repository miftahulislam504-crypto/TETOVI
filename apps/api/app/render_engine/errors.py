"""Exceptions shared by the render engine."""


class RenderError(Exception):
    """A render step failed. The message is shown to the user."""


class RenderCancelled(RenderError):
    """The user stopped the render."""


class PackageError(RenderError):
    """The render package is missing something or contradicts itself."""
