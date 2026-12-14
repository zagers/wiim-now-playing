from __future__ import annotations

import base64

import requests

API_BASE = "https://api.tidbyt.com"


class TidbytError(RuntimeError):
    """Raised when a TidByt API call fails. Never includes the token."""


class TidbytClient:
    def __init__(
        self,
        token: str,
        device_id: str,
        installation_id: str,
        timeout: float = 15.0,
    ) -> None:
        self.token = token
        self.device_id = device_id
        self.installation_id = installation_id
        self.timeout = timeout

    def _post(self, payload: dict) -> None:
        url = f"{API_BASE}/v0/devices/{self.device_id}/push"
        try:
            response = requests.post(
                url,
                json=payload,
                headers={"Authorization": f"Bearer {self.token}"},
                timeout=self.timeout,
            )
        except requests.RequestException as exc:
            raise TidbytError(f"TidByt push failed: {type(exc).__name__}") from None
        if response.status_code != 200:
            raise TidbytError(f"TidByt push failed: HTTP {response.status_code}")

    def push_image(self, image_data: bytes, background: bool = True) -> None:
        payload = {
            "image": base64.b64encode(image_data).decode("ascii"),
            "installationID": self.installation_id,
            "background": background,
        }
        self._post(payload)

    def push_png(self, png: bytes, background: bool = True) -> None:
        self.push_image(png, background=background)
