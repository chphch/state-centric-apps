# Firefly III v6.7.9 (the official image, pinned by digest) with the fixes in NOTES.md: patches 1, 2 and 4.
# 3-first-foreign-amount.optional.patch is not applied (the update it was meant to fix already completes; NOTES.md).
FROM fireflyiii/core@sha256:d51ab6a3a7b91a5c892441578e0da7f2935f84f36bd1151fc3833acc6e060871
COPY --chown=www-data:www-data 1-batch-finish.patch 2-link-update.patch 4-piggy-amount.patch /tmp/ff-patches/
# Apply each patch exactly (no fuzz), then check the patched files parse; the build fails if either step fails.
RUN set -e; cd /var/www/html; \
    for p in /tmp/ff-patches/*.patch; do patch -p1 --forward --batch --fuzz=0 < "$p"; done; \
    for f in app/Api/V1/Controllers/System/BatchController.php \
             app/Api/V1/Requests/Models/TransactionLink/UpdateRequest.php \
             app/Api/V1/Requests/Models/PiggyBank/StoreRequest.php; do php -l "$f"; done; \
    rm -rf /tmp/ff-patches
