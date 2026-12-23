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

echo "Waiting for the app to answer..."
ok=0
for i in $(seq 1 20); do
  if curl -fsS http://localhost/api/health > /dev/null; then
    ok=1
    break
  fi
  sleep 3
done

if [ "$ok" != 1 ]; then
  echo "Health check FAILED. Last backend and frontend logs:"
  $COMPOSE logs --tail 50
  exit 1
fi

echo "Deployed image tag: $IMAGE_TAG"
