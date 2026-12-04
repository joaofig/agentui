from typing import Any

import pydantic_monty as pm
from haystack_integrations.tools.monty import MontyPythonTool
from haystack_integrations.tools.monty.python_tool import _format_output
from pydantic_monty import (
    CollectString,
    MontyCrashedError,
    MontyRuntimeError,
    MontySyntaxError,
    MontyTypingError,
)


class PythonTool(MontyPythonTool):
    def __init__(
        self,
        *,
        name: str = "run_python",
        description: str | None = None,
        resource_limits: pm.ResourceLimits | None = None,
        inputs: dict | None = None,
        external_lookup: dict[str, Any] | None = None,
        type_check: bool = False,
        type_check_stubs: str = "",
        max_output_chars: int = 20_000,
    ) -> None:
        super().__init__(
            name=name,
            description=description,
            resource_limits=resource_limits,
            type_check=type_check,
            max_output_chars=max_output_chars,
        )
        self.type_check_stubs = type_check_stubs
        self.inputs = inputs
        self.external_lookup = external_lookup

    def _invoke(self, code: str) -> str:
        pool = self._get_pool()
        collector = CollectString()
        result = None
        error = None
        try:
            with pool.checkout(
                limits=self._resource_limits,
                type_check=self._type_check,
                type_check_stubs=self.type_check_stubs,
            ) as session:
                result = session.feed_run(
                    code,
                    print_callback=collector,
                    inputs=self.inputs,
                    external_lookup=self.external_lookup,
                )
        except (MontySyntaxError, MontyRuntimeError, MontyTypingError) as e:
            error = e.display()
        except MontyCrashedError as e:
            # Code stuck inside a long-running builtin, such as a huge integer power,
            # can't be interrupted by the sandbox's own time limit; the pool then
            # kills the worker and replaces it.
            if e.timed_out:
                error = (
                    "TimeoutError: the code exceeded the time limit and the sandbox "
                    f"was stopped ({e})"
                )
            else:
                error = f"The sandbox process crashed and was restarted ({e})"
        return _format_output(
            output=collector.output,
            result=result,
            error=error,
            max_chars=self._max_output_chars,
        )
