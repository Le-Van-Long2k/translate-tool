.PHONY: run_with_google_translate \
	run_with_local_llm run_with_llm stop status \
	running_services logs run_backend build_first_backend rebuild_fastapi \
	check_size_docker remove_all_docker docker_status

run_with_google_translate:
	sed -i 's/^TRANSLATE_MODEL=.*/TRANSLATE_MODEL=google_translator/' .env
	docker compose down
	docker compose up -d turbo-ocr translator-backend

run_with_local_llm:
	sed -i 's/^TRANSLATE_MODEL=.*/TRANSLATE_MODEL=llm_translator/' .env
	docker compose down
	docker compose up -d turbo-ocr translator-backend

stop:
	docker compose stop

status:
	docker compose ps

running_services:
	docker compose ps --services --filter status=running

logs:
	docker compose logs --tail=100

run_backend:
	docker compose up -d translator-backend

build_first_backend:
	rm -rf .venv
	rm -rf logs/*
	cp -f .env.example .env
	docker compose up -d --build

rebuild_fastapi:
	docker compose stop translator-backend
	docker compose up -d --build translator-backend

check_size_docker:
	docker system df

remove_all_docker:
	docker ps -aq | xargs -r docker rm -f
	docker images -aq | xargs -r docker rmi -f
	docker volume ls -q | xargs -r docker volume rm
	docker network prune -f
	docker builder prune -a -f
	docker system prune -a --volumes -f

docker_status:
	docker stats