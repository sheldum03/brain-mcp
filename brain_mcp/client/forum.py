"""Forum domain — delegates to forum_functions.py."""

from typing import Any, Dict, List


class ForumMixin:
    def get_glossary_terms(self, cookies=None, email=None, password=None) -> List[Dict[str, str]]:
        """Get glossary terms from forum."""
        try:
            try:
                from forum_functions import forum_client as fc
            except ImportError:
                fc = None

            if fc is None:
                raise RuntimeError("forum_functions.forum_client not available")

            import asyncio
            loop = asyncio.new_event_loop()
            try:
                return loop.run_until_complete(
                    fc.get_glossary_terms(cookies=cookies, email=email, password=password)
                )
            finally:
                loop.close()
        except Exception as e:
            self.log(f"Failed to get glossary terms: {str(e)}", "ERROR")
            raise

    def search_forum_posts(
        self, cookies=None, email=None, password=None,
        search_query: str = "", max_results: int = 50,
    ) -> Dict[str, Any]:
        """Search forum posts."""
        try:
            try:
                from forum_functions import forum_client as fc
            except ImportError:
                fc = None

            if fc is None:
                raise RuntimeError("forum_functions.forum_client not available")

            import asyncio
            loop = asyncio.new_event_loop()
            try:
                return loop.run_until_complete(
                    fc.search_forum_posts(
                        cookies=cookies, email=email, password=password,
                        search_query=search_query, max_results=max_results,
                    )
                )
            finally:
                loop.close()
        except Exception as e:
            self.log(f"Failed to search forum posts: {str(e)}", "ERROR")
            raise

    def read_forum_post(
        self, cookies=None, email=None, password=None,
        article_id: str = "", include_comments: bool = True,
    ) -> Dict[str, Any]:
        """Get forum post."""
        try:
            try:
                from forum_functions import forum_client as fc
            except ImportError:
                fc = None

            if fc is None:
                raise RuntimeError("forum_functions.forum_client not available")

            import asyncio
            loop = asyncio.new_event_loop()
            try:
                return loop.run_until_complete(
                    fc.read_full_forum_post(
                        cookies=cookies, email=email, password=password,
                        post_url_or_id=article_id, include_comments=include_comments,
                    )
                )
            finally:
                loop.close()
        except Exception as e:
            self.log(f"Failed to read forum post: {str(e)}", "ERROR")
            raise
