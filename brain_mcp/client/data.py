"""Data exploration domain — datasets, datafields, operators."""

from typing import Any, Dict, Optional


class DataMixin:
    def get_datasets(
        self,
        instrument_type: str = "EQUITY",
        region: str = "USA",
        delay: int = 1,
        universe: str = "TOP3000",
        theme: str = "false",
        search: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Get available datasets."""
        self.ensure_authenticated()

        try:
            params = {
                'instrumentType': instrument_type,
                'region': region,
                'delay': delay,
                'universe': universe,
                'theme': theme
            }
            if search:
                params['search'] = search

            response = self.session.get(f"{self.base_url}/data-sets", params=params)
            response.raise_for_status()
            response_json = response.json()
            response_json['extraNote'] = (
                "if your returned result is 0, you may want to check your parameter by "
                "using get_platform_setting_options tool to got correct parameter"
            )
            return response_json
        except Exception as e:
            self.log(f"Failed to get datasets: {str(e)}", "ERROR")
            raise

    def get_datafields(
        self,
        instrument_type: str = "EQUITY",
        region: str = "USA",
        delay: int = 1,
        universe: str = "TOP3000",
        theme: str = "false",
        dataset_id: Optional[str] = None,
        data_type: str = "",
        search: Optional[str] = None,
        limit: int = 50,
        offset: int = 0,
    ) -> Dict[str, Any]:
        """Get available data fields."""
        self.ensure_authenticated()

        try:
            params = {
                'instrumentType': instrument_type,
                'region': region,
                'delay': delay,
                'universe': universe,
                'limit': str(limit),
                'offset': str(offset),
            }

            if data_type != 'ALL':
                params['type'] = data_type

            if dataset_id:
                params['dataset.id'] = dataset_id
            if search:
                params['search'] = search

            response = self.session.get(f"{self.base_url}/data-fields", params=params)
            response.raise_for_status()
            response_json = response.json()
            response_json['extraNote'] = (
                "if your returned result is 0, you may want to check your parameter by "
                "using get_platform_setting_options tool to got correct parameter"
            )
            return response_json
        except Exception as e:
            self.log(f"Failed to get datafields: {str(e)}", "ERROR")
            raise

    def get_operators(self) -> Dict[str, Any]:
        """Get available operators for alpha creation."""
        self.ensure_authenticated()

        try:
            response = self.session.get(f"{self.base_url}/operators")
            response.raise_for_status()
            operators_data = response.json()

            if isinstance(operators_data, list):
                return {"operators": operators_data, "count": len(operators_data)}
            return operators_data
        except Exception as e:
            self.log(f"Failed to get operators: {str(e)}", "ERROR")
            raise
