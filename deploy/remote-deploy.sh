# Runs ON the EC2 server, started by the deploy workflow through AWS Systems Manager.
# The workflow puts a few lines in front of this file first: strict mode, REGISTRY,
# IMAGE_TAG, AWS_REGION, and it writes docker-compose.prod.yml into the app folder.

COMPOSE="docker compose -p interview-coach -f docker-compose.prod.yml"

echo "Logging in to ECR with the server's own IAM role..."
/snap/bin/aws ecr get-login-password --region "$AWS_REGION" \
  | docker login --username AWS --password-stdin "$REGISTRY"

echo "Pulling new images..."
$COMPOSE pull

echo "Restarting containers..."
$COMPOSE up -d --remove-orphans
docker image prune -f > /dev/null
$COMPOSE ps

# Ask nginx (inside the frontend container) for /api/health. That request travels
# nginx -> backend, so one check proves both containers work together.
echo "Waiting for the app to answer..."
ok=0
for i in $(seq 1 20); do
  if $COMPOSE exec -T frontend wget -qO- http://127.0.0.1/api/health > /dev/null 2>&1; then
    ok=1
    break
  fi
  sleep 3
done

if [ "$ok" != 1 ]; then
  echo "Health check FAILED. Last logs:"
  $COMPOSE logs --tail 50
  exit 1
fi

# Informational only: does the public HTTPS address work yet? (It needs DNS and a certificate.)
DOMAIN=$(grep -E '^DOMAIN=' .env | cut -d= -f2- || true)
if [ -n "$DOMAIN" ]; then
  if curl -fsS --max-time 15 "https://$DOMAIN/api/health" > /dev/null 2>&1; then
    echo "Public check OK: https://$DOMAIN"
  else
    echo "Note: https://$DOMAIN did not answer yet. DNS or the certificate may still be settling."
  fi
fi

echo "Deployed image tag: $IMAGE_TAG"
