"""
(c) 2017 DigitalOcean

Licensed under the Apache License, Version 2.0 (the "License");
you may not use this file except in compliance with the License.
You may obtain a copy of the License at

  http://www.apache.org/licenses/LICENSE-2.0

Unless required by applicable law or agreed to in writing, software
distributed under the License is distributed on an "AS IS" BASIS,
WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
See the License for the specific language governing permissions and
limitations under the License.
"""

from .api import Api, api
from .core.response import Record, RecordSet
from .exceptions import (
    AuthenticationError,
    AuthorizationError,
    ConflictError,
    ContentError,
    CountCappedError,
    ParameterValidationError,
    PreconditionFailedError,
    PreconditionRequiredError,
    ReadOnlyResourceError,
    RequestError,
    TransportError,
    ValidationError,
)

__version__ = "1.0.0rc4"


__all__ = [
    "Api",
    "AuthenticationError",
    "AuthorizationError",
    "ConflictError",
    "ContentError",
    "CountCappedError",
    "ParameterValidationError",
    "PreconditionFailedError",
    "PreconditionRequiredError",
    "ReadOnlyResourceError",
    "Record",
    "RecordSet",
    "RequestError",
    "TransportError",
    "ValidationError",
    "__version__",
    "api",
]
