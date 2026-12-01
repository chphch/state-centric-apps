# The environment's image: the Firefox 12 image (./Dockerfile, built as zotero-ff12) with the HTTP door and the start
# script. Nothing of Zotero is in it: the release's source and the bridge extension are mounted when it runs.
FROM zotero-ff12
COPY proxy.py run.sh /opt/zt/
