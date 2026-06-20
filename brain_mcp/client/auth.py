"""Authentication domain for BrainApiClient."""

import base64
import sys
from time import sleep
from typing import Any, Dict, Optional

import requests

from config import load_config


class AuthMixin:
    def authenticate(self, email: str, password: str) -> Dict[str, Any]:
        """Authenticate with WorldQuant BRAIN platform with biometric support."""
        self.log("🔐 Starting Authentication process...", "INFO")

        try:
            self.auth_credentials = {'email': email, 'password': password}
            self.session.cookies.clear()
            self.session.auth = None

            credentials = f"{email}:{password}"
            encoded_credentials = base64.b64encode(credentials.encode()).decode()

            headers = {
                'Authorization': f'Basic {encoded_credentials}'
            }

            response = self.session.post(
                'https://api.worldquantbrain.com/authentication',
                headers=headers
            )

            if response.status_code == 201:
                self.log("Authentication successful", "SUCCESS")
                jwt_token = self.session.cookies.get('t')
                if jwt_token:
                    self.log("JWT token automatically stored by session", "SUCCESS")
                else:
                    self.log("⚠️ No JWT token found in session", "WARNING")

                return {
                    'user': {'email': email},
                    'status': 'authenticated',
                    'permissions': ['read', 'write'],
                    'message': 'Authentication successful',
                    'status_code': response.status_code,
                    'has_jwt': jwt_token is not None
                }

            elif response.status_code == 401:
                www_auth = response.headers.get("WWW-Authenticate")
                location = response.headers.get("Location")

                if www_auth == "persona" and location:
                    self.log("🔴 Biometric authentication required", "INFO")
                    from urllib.parse import urljoin
                    biometric_url = urljoin(response.url, location)
                    return self._handle_biometric_auth(biometric_url, email)
                else:
                    raise Exception("Incorrect email or password")
            else:
                raise Exception(f"Authentication failed with status code: {response.status_code}")

        except requests.HTTPError as e:
            self.log(f"❌ HTTP error during authentication: {e}", "ERROR")
            raise
        except Exception as e:
            self.log(f"❌ Authentication failed: {str(e)}", "ERROR")
            raise

    def _handle_biometric_auth(self, biometric_url: str, email: str) -> Dict[str, Any]:
        """Handle biometric authentication using browser automation."""
        self.log("🌐 Starting biometric authentication...", "INFO")

        try:
            import asyncio
            from playwright.async_api import async_playwright

            loop = asyncio.new_event_loop()
            try:
                result = loop.run_until_complete(
                    self._run_biometric_auth(biometric_url, email)
                )
                return result
            finally:
                loop.close()

        except Exception as e:
            self.log(f"❌ Biometric authentication failed: {str(e)}", "ERROR")
            raise

    async def _run_biometric_auth(self, biometric_url: str, email: str) -> Dict[str, Any]:
        """Internal async runner for biometric auth via Playwright."""
        from playwright.async_api import async_playwright

        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=False)
            page = await browser.new_page()

            self.log("🌐 Opening browser for biometric authentication...", "INFO")
            await page.goto(biometric_url)
            self.log("Browser page loaded successfully", "SUCCESS")

            print("\n" + "=" * 60, file=sys.stderr)
            print("BIOMETRIC AUTHENTICATION REQUIRED", file=sys.stderr)
            print("=" * 60, file=sys.stderr)
            print("Browser window is open with biometric authentication page", file=sys.stderr)
            print("Complete the biometric authentication in the browser", file=sys.stderr)
            print("The system will automatically check when you're done...", file=sys.stderr)
            print("=" * 60, file=sys.stderr)

            max_attempts = 60
            attempt = 0

            while attempt < max_attempts:
                sleep(5)
                attempt += 1

                check_response = self.session.post(biometric_url)
                self.log(
                    f"🔄 Checking authentication status (attempt {attempt}/{max_attempts}): "
                    f"{check_response.status_code}", "INFO"
                )

                if check_response.status_code == 201:
                    self.log("Biometric authentication successful!", "SUCCESS")
                    await browser.close()

                    jwt_token = self.session.cookies.get('t')
                    if jwt_token:
                        self.log("JWT token received", "SUCCESS")

                    return {
                        'user': {'email': email},
                        'status': 'authenticated',
                        'permissions': ['read', 'write'],
                        'message': 'Biometric authentication successful',
                        'status_code': check_response.status_code,
                        'has_jwt': jwt_token is not None
                    }

            await browser.close()
            raise Exception("Biometric authentication timed out")

    def is_authenticated(self) -> bool:
        """Check if currently authenticated using JWT token."""
        try:
            jwt_token = self.session.cookies.get('t')
            if not jwt_token:
                self.log("❌ No JWT token found", "INFO")
                return False

            response = self.session.get(f"{self.base_url}/authentication")
            if response.status_code == 200:
                return True
            elif response.status_code == 401:
                self.log("❌ JWT token expired or invalid (401)", "INFO")
                return False
            else:
                self.log(f"⚠️ Unexpected status code during auth check: {response.status_code}", "WARNING")
                return False
        except Exception as e:
            self.log(f"❌ Error checking authentication: {str(e)}", "ERROR")
            return False

    def ensure_authenticated(self):
        """Ensure authentication is valid, re-authenticate if needed."""
        if not self.is_authenticated():
            if not self.auth_credentials:
                self.log("No credentials in memory, loading from config...", "INFO")
                config = load_config()
                creds = config.get("credentials", {})
                email = creds.get("email")
                # Password is intentionally NOT persisted to config for security.
                # If only email exists in config without a password, we cannot
                # re-authenticate automatically — the user must provide the password.
                password = creds.get("password")
                if not email:
                    raise Exception(
                        "Authentication credentials not found in config. "
                        "Please authenticate first."
                    )
                if not password:
                    raise Exception(
                        "Email found in config but password is not stored for security "
                        "reasons. Please provide your password explicitly to re-authenticate."
                    )
                self.auth_credentials = {'email': email, 'password': password}

            self.log("Re-authenticating...", "INFO")
            self.authenticate(self.auth_credentials['email'], self.auth_credentials['password'])

    def get_authentication_status(self) -> Optional[Dict[str, Any]]:
        """Get current authentication status and user info."""
        try:
            response = self.session.get(f"{self.base_url}/users/self")
            response.raise_for_status()
            return response.json()
        except Exception as e:
            self.log(f"Failed to get auth status: {str(e)}", "ERROR")
            return None
