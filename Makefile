.PHONY: help setup run start start-backend start-frontend stop clean test

help:
	@echo "Elastic Chaos Engineering Training Platform"
	@echo ""
	@echo "Quick Start:"
	@echo "  make setup          One-time setup (install dependencies)"
	@echo "  make run            🚀 Start everything + open browser"
	@echo ""
	@echo "Running:"
	@echo "  make start          Start backend + frontend (no browser)"
	@echo "  make start-backend  Start backend only (port 8000)"
	@echo "  make start-frontend Start frontend only (port 3000)"
	@echo "  make stop           Stop all services"
	@echo ""
	@echo "Development:"
	@echo "  make test           Run all tests"
	@echo "  make clean          Clean generated files"

setup:
	@echo "🚀 Setting up Chaos Training Platform..."
	@./scripts/setup.sh

run:
	@echo "🚀 Starting Chaos Training Platform..."
	@echo ""
	@make stop > /dev/null 2>&1 || true
	@echo "⚙️  Starting backend..."
	@cd backend && make start-dev > /tmp/chaos-backend.log 2>&1 & \
	BACKEND_PID=$$!; \
	sleep 2; \
	echo "⚙️  Starting frontend..."; \
	cd frontend && npm run dev > /tmp/chaos-frontend.log 2>&1 & \
	FRONTEND_PID=$$!; \
	sleep 2; \
	echo ""; \
	echo "✅ Services running:"; \
	echo "   Frontend: http://localhost:3000"; \
	echo "   Backend:  http://localhost:8000"; \
	echo "   API Docs: http://localhost:8000/docs"; \
	echo ""; \
	echo "🌐 Opening browser..."; \
	if command -v open > /dev/null; then \
		open http://localhost:3000; \
	elif command -v xdg-open > /dev/null; then \
		xdg-open http://localhost:3000; \
	else \
		echo "   ⚠️  Could not auto-open browser. Visit http://localhost:3000"; \
	fi; \
	echo ""; \
	echo "📋 Logs:"; \
	echo "   Backend:  tail -f /tmp/chaos-backend.log"; \
	echo "   Frontend: tail -f /tmp/chaos-frontend.log"; \
	echo ""; \
	echo "Press Ctrl+C to stop, or run 'make stop'"; \
	echo ""; \
	trap 'make stop' INT; \
	wait

start:
	@echo "🚀 Starting Chaos Training Platform..."
	@echo ""
	@echo "Frontend: http://localhost:3000"
	@echo "Backend:  http://localhost:8000"
	@echo "API Docs: http://localhost:8000/docs"
	@echo ""
	@echo "Press Ctrl+C to stop"
	@echo ""
	@(trap 'make stop' INT; \
	  cd backend && make start-dev & \
	  cd frontend && npm run dev & \
	  wait)

start-backend:
	cd backend && make start-dev

start-frontend:
	cd frontend && npm run dev

stop:
	@echo "🛑 Stopping services..."
	@pkill -f "uvicorn" || true
	@pkill -f "vite" || true
	@echo "✅ Stopped"

test:
	@echo "Running backend tests..."
	cd backend && make test
	@echo ""
	@echo "Running frontend tests..."
	cd frontend && npm test || true

clean:
	@echo "Cleaning generated files..."
	cd backend && make clean
	cd frontend && rm -rf node_modules dist .vite || true
	@echo "✅ Clean complete"
