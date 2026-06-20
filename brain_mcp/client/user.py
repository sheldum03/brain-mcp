"""User domain — profile, alphas, activities, competitions."""

from typing import Any, Dict, Optional


class UserMixin:
    def get_user_alphas(
        self,
        stage: str = "OS",
        limit: int = 30,
        offset: int = 0,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        submission_start_date: Optional[str] = None,
        submission_end_date: Optional[str] = None,
        order: Optional[str] = None,
        hidden: Optional[bool] = None,
    ) -> Dict[str, Any]:
        """Get user's alphas with advanced filtering."""
        self.ensure_authenticated()

        try:
            params = {
                "stage": stage,
                "limit": limit,
                "offset": offset,
            }
            if start_date:
                params["dateCreated>"] = start_date
            if end_date:
                params["dateCreated<"] = end_date
            if submission_start_date:
                params["dateSubmitted>"] = submission_start_date
            if submission_end_date:
                params["dateSubmitted<"] = submission_end_date
            if order:
                params["order"] = order
            if hidden is not None:
                params["hidden"] = str(hidden).lower()

            response = self.session.get(
                f"{self.base_url}/users/self/alphas", params=params
            )
            response.raise_for_status()
            return response.json()
        except Exception as e:
            self.log(f"Failed to get user alphas: {str(e)}", "ERROR")
            raise

    def get_user_profile(self, user_id: str = "self") -> Dict[str, Any]:
        """Get user profile information."""
        self.ensure_authenticated()

        try:
            response = self.session.get(f"{self.base_url}/users/{user_id}")
            response.raise_for_status()
            return response.json()
        except Exception as e:
            self.log(f"Failed to get user profile: {str(e)}", "ERROR")
            raise

    def get_user_activities(
        self, user_id: str, grouping: Optional[str] = None
    ) -> Dict[str, Any]:
        """Get user activity diversity data."""
        self.ensure_authenticated()

        try:
            params = {}
            if grouping:
                params['grouping'] = grouping

            response = self.session.get(
                f"{self.base_url}/users/{user_id}/activities", params=params
            )
            response.raise_for_status()
            return response.json()
        except Exception as e:
            self.log(f"Failed to get user activities: {str(e)}", "ERROR")
            raise

    def get_user_competitions(
        self, user_id: Optional[str] = None
    ) -> Dict[str, Any]:
        """Get list of competitions the user is participating in."""
        self.ensure_authenticated()

        try:
            if not user_id:
                user_response = self.session.get(f"{self.base_url}/users/self")
                if user_response.status_code == 200:
                    user_data = user_response.json()
                    user_id = user_data.get('id')
                else:
                    user_id = 'self'

            response = self.session.get(f"{self.base_url}/users/{user_id}/competitions")
            response.raise_for_status()
            return response.json()
        except Exception as e:
            self.log(f"Failed to get user competitions: {str(e)}", "ERROR")
            raise
