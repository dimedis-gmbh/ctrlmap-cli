---
status: review
---

# Etag MD5 comparison

Before a document is downloaded, get the Etag from AWS via a range request and compare against the md5sum of a potentially existing local file.
If the local file has the same name and same md5, skip the download and print "skipped, already downloaded".
