"""Meta webhook manzilini moslash. Ishga tushirish: python -m unittest bot.meta_webhook_test"""
import asyncio
import unittest

from .meta_webhook import sync_callbacks

TOKENS = {"instagram": "ig-verify", "page": "fb-verify"}


class FakeApi:
    def __init__(self, subs, fail=()):
        self.subs, self.fail, self.posts = subs, set(fail), []

    async def __call__(self, method, path, params):
        if method == "GET":
            return {"data": self.subs}
        self.posts.append(params)
        if params["object"] in self.fail:
            raise RuntimeError("HTTP 400: callback tekshiruvi o'tmadi")
        return {"success": True}


def subs(ig_url, page_url):
    return [{"object": "instagram", "callback_url": ig_url, "active": True,
             "fields": [{"name": "messages", "version": "v27.0"}, {"name": "comments", "version": "v27.0"}]},
            {"object": "page", "callback_url": page_url, "active": True,
             "fields": [{"name": "messages"}, {"name": "feed"}]},
            {"object": "user", "callback_url": "https://eski.example/x", "fields": [{"name": "name"}]}]


def run(coro):
    return asyncio.run(coro)


class MetaWebhookTest(unittest.TestCase):
    def test_eski_manzil_yangilanadi(self):
        api = FakeApi(subs("https://eski-a.trycloudflare.com/instagram/webhook",
                           "https://eski-b.trycloudflare.com/facebook/webhook"))
        updated, failed = run(sync_callbacks(api, "123", "https://yangi.trycloudflare.com/", TOKENS))
        self.assertEqual((updated, failed), (["instagram", "page"], []))
        self.assertEqual(api.posts, [
            {"object": "instagram", "callback_url": "https://yangi.trycloudflare.com/instagram/webhook",
             "verify_token": "ig-verify", "fields": "messages,comments"},
            {"object": "page", "callback_url": "https://yangi.trycloudflare.com/facebook/webhook",
             "verify_token": "fb-verify", "fields": "messages,feed"}])   # "user" obyektiga tegilmaydi

    def test_manzil_togri_bolsa_hech_narsa_qilmaydi(self):
        api = FakeApi(subs("https://y.trycloudflare.com/instagram/webhook", "https://y.trycloudflare.com/facebook/webhook"))
        self.assertEqual(run(sync_callbacks(api, "123", "https://y.trycloudflare.com", TOKENS)), ([], []))
        self.assertEqual(api.posts, [])

    def test_maydonsiz_obuna_standart_maydonlar_bilan(self):
        s = subs("https://y/instagram/webhook", "https://y/facebook/webhook")
        s[0]["fields"] = None                    # Meta shunday qaytardi: Instagram obunasida maydon yo'q
        api = FakeApi(s)
        self.assertEqual(run(sync_callbacks(api, "123", "https://y", TOKENS)), (["instagram"], []))
        self.assertEqual(api.posts[0]["fields"], "messages,comments")

    def test_ochiq_integratsiya_tegilmaydi_xato_boshqasini_toxtatmaydi(self):
        api = FakeApi(subs("https://a/instagram/webhook", "https://b/facebook/webhook"), fail={"instagram"})
        self.assertEqual(run(sync_callbacks(api, "123", "https://c", TOKENS)), (["page"], ["instagram"]))
        api = FakeApi(subs("https://a/instagram/webhook", "https://b/facebook/webhook"))
        self.assertEqual(run(sync_callbacks(api, "123", "https://c", {"instagram": "ig-verify", "page": ""})),
                         (["instagram"], []))   # Facebook o'chiq: uning obunasiga tegilmaydi
        self.assertEqual([p["object"] for p in api.posts], ["instagram"])


if __name__ == "__main__":
    unittest.main()
