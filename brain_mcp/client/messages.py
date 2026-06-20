"""Messages domain — with embedded image extraction."""

import base64
import os
import pathlib
import re
from typing import Any, Dict, List, Optional, Tuple


class MessagesMixin:
    def get_messages(
        self, limit: Optional[int] = None, offset: int = 0
    ) -> Dict[str, Any]:
        """Get messages for the current user with optional pagination.

        Image handling strategies (env: BRAIN_MESSAGE_IMAGE_MODE):
          - placeholder (default): save images to message_images/ and replace with path
          - ignore: strip image tags entirely
          - keep: leave description unchanged
        """
        self.ensure_authenticated()

        image_handling = os.environ.get("BRAIN_MESSAGE_IMAGE_MODE", "placeholder").lower()
        save_dir = pathlib.Path("message_images")

        def process_description(
            desc: str, message_id: str
        ) -> Tuple[str, List[str]]:
            try:
                if not desc or image_handling == "keep":
                    return desc, []

                img_tag_pattern = re.compile(
                    r"<img[^>]+src=\"(data:image/[^\"]+)\"[^>]*>", re.IGNORECASE
                )
                matches = list(img_tag_pattern.finditer(desc))
                if not matches:
                    heuristic_pattern = re.compile(
                        r"([A-Za-z0-9+/]{500,}={0,2})\"\s*</img>"
                    )
                    if image_handling != "keep" and heuristic_pattern.search(desc):
                        placeholder = (
                            "[Embedded image removed - large base64 sequence truncated]"
                        )
                        return heuristic_pattern.sub(placeholder + "</img>", desc), []
                    return desc, []

                if image_handling == "placeholder" and not save_dir.exists():
                    try:
                        save_dir.mkdir(parents=True, exist_ok=True)
                    except Exception as e:
                        self.log(
                            f"Could not create image save directory: {e}", "WARNING"
                        )

                new_desc = desc
                attachments: List[str] = []
                for idx, match in enumerate(matches, start=1):
                    data_uri = match.group(1)
                    if not data_uri.lower().startswith("data:image"):
                        continue
                    if "," not in data_uri:
                        continue
                    header, b64_data = data_uri.split(",", 1)
                    mime_part = header.split(";")[0]
                    ext = "png"
                    if "/" in mime_part:
                        ext = mime_part.split("/")[1]
                    safe_ext = (ext or "img").split("?")[0]

                    if image_handling == "ignore":
                        replacement = f"[Image removed: {safe_ext}]"
                    elif image_handling == "placeholder":
                        file_name = f"{message_id}_{idx}.{safe_ext}"
                        file_path = save_dir / file_name
                        try:
                            if len(b64_data) > 7_000_000:
                                raise ValueError("Image too large to decode safely")
                            with open(file_path, "wb") as f:
                                f.write(base64.b64decode(b64_data))
                            attachments.append(str(file_path))
                            replacement = f"[Image extracted -> {file_path}]"
                        except Exception as e:
                            self.log(
                                f"Failed to decode embedded image in message "
                                f"{message_id}: {e}", "WARNING"
                            )
                            replacement = "[Image extraction failed - content omitted]"
                    else:
                        replacement = "[Embedded image]"

                    original_tag = match.group(0)
                    new_desc = new_desc.replace(original_tag, replacement, 1)

                return new_desc, attachments

            except UnicodeEncodeError as ue:
                self.log(f"Unicode encoding error in process_description: {ue}", "WARNING")
                return desc, []
            except Exception as e:
                self.log(f"Error in process_description: {e}", "WARNING")
                return desc, []

        try:
            params = {}
            if limit is not None:
                params['limit'] = limit
            if offset > 0:
                params['offset'] = offset

            response = self.session.get(
                f"{self.base_url}/users/self/messages", params=params
            )
            response.raise_for_status()
            data = response.json()

            results = data.get('results', [])
            for msg in results:
                try:
                    desc = msg.get('description')
                    processed_desc, attachments = process_description(
                        desc, msg.get('id', 'msg')
                    )
                    if attachments or desc != processed_desc:
                        msg['description'] = processed_desc
                        if attachments:
                            msg['extracted_images'] = attachments
                        else:
                            msg['sanitized'] = True
                except UnicodeEncodeError as ue:
                    self.log(
                        f"Unicode encoding error sanitizing message {msg.get('id')}: {ue}",
                        "WARNING"
                    )
                    continue
                except Exception as inner_e:
                    self.log(
                        f"Failed to sanitize message {msg.get('id')}: {inner_e}",
                        "WARNING"
                    )

            data['results'] = results
            data['image_handling'] = image_handling
            return data
        except UnicodeEncodeError as ue:
            self.log(f"Failed to get messages due to encoding error: {str(ue)}", "ERROR")
            raise
        except Exception as e:
            self.log(f"Failed to get messages: {str(e)}", "ERROR")
            raise

    def expand_nested_data(self, data: List[Dict[str, Any]], preserve_original: bool = True) -> List[Dict[str, Any]]:
        """Flatten complex nested data structures into tabular format."""
        try:
            import pandas as pd
            df = pd.json_normalize(data, sep='_')
            if preserve_original:
                original_df = pd.DataFrame(data)
                df = pd.concat([original_df, df], axis=1)
                df = df.loc[:, ~df.columns.duplicated()]
            return df.to_dict(orient='records')
        except Exception as e:
            self.log(f"Failed to expand nested data: {str(e)}", "ERROR")
            raise
