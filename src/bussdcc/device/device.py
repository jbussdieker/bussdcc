import traceback
from typing import Optional, TypeVar, Generic

from bussdcc.device import DeviceProtocol
from bussdcc.context import ContextProtocol
from bussdcc import message

ConfigT = TypeVar("ConfigT")


class Device(Generic[ConfigT], DeviceProtocol[ConfigT]):
    kind: str = "device"
    id: str
    ctx: Optional[ContextProtocol]

    def __init__(self, *, id: str, config: Optional[ConfigT] = None):
        self.id = id
        self.ctx = None
        self._config = config
        self._online = False
        self._consecutive_failures = 0

    @property
    def online(self) -> bool:
        return self._online

    @property
    def config(self) -> ConfigT:
        if self._config is None:
            raise RuntimeError("Device not configured")
        return self._config

    @property
    def attached(self) -> bool:
        return self.ctx is not None

    @property
    def consecutive_failures(self) -> int:
        return self._consecutive_failures

    def attach(self, ctx: ContextProtocol) -> None:
        if self.ctx is not None:
            raise RuntimeError("Device already attached")

        self.ctx = ctx

        ctx.emit(message.DeviceAttached(device=self.id, kind=self.kind))

        try:
            self._connect()
        except Exception as e:
            self.report_failure("connect", e)
            return

        self.report_success()
        self.set_online()

    def detach(self) -> None:
        if not self.attached:
            return

        try:
            self._disconnect()
        except Exception as e:
            self.report_failure("disconnect", e)
        finally:
            self.set_offline()

            if self.ctx is not None:
                self.ctx.emit(message.DeviceDetached(device=self.id, kind=self.kind))

            self.ctx = None

    def _connect(self) -> None:
        """Acquire and initialize the underlying resource."""
        pass

    def _disconnect(self) -> None:
        """Release resources, including partially initialized resources.

        Must tolerate an unsuccessful connection attempt.
        """
        pass

    def _reconnect(self) -> bool:
        """Reacquire the resource without declaring operational success."""
        if not self.attached:
            raise RuntimeError("Device not attached")

        self.set_offline()

        try:
            self._disconnect()
        except Exception as e:
            self.report_failure("disconnect", e)
            return False

        try:
            self._connect()
        except Exception as e:
            self.report_failure("connect", e)
            return False

        return True

    def report_failure(self, operation: str, error: Exception | str) -> None:
        self._consecutive_failures += 1

        if isinstance(error, Exception):
            description = repr(error)
            tb = (
                "".join(traceback.format_exception(error))
                if error.__traceback__ is not None
                else None
            )
        else:
            description = error
            tb = None

        if self.ctx is not None:
            self.ctx.emit(
                message.DeviceError(
                    device=self.id,
                    kind=self.kind,
                    operation=operation,
                    error=description,
                    traceback=tb,
                )
            )

    def report_success(self) -> None:
        self._consecutive_failures = 0

    def set_online(self) -> None:
        if not self.attached:
            raise RuntimeError("Device not attached")

        if not self._online:
            self._online = True
            if self.ctx:
                self.ctx.emit(message.DeviceOnline(device=self.id, kind=self.kind))

    def set_offline(self) -> None:
        if self._online:
            self._online = False
            if self.ctx:
                self.ctx.emit(message.DeviceOffline(device=self.id, kind=self.kind))
