import json
from http.client import HTTPConnection

conn = HTTPConnection("127.0.0.1", 8000, timeout=5)
url = "https://example.org/check"
conn.request("POST", "/api/shorten", json.dumps({"url": url}), {"Content-Type": "application/json"})
response = conn.getresponse()
assert response.status == 201, response.read()
code = json.load(response)["short_code"]
conn.request("GET", "/" + code)
response = conn.getresponse()
assert response.status == 302 and response.getheader("Location") == url
print("Create and redirect passed")
