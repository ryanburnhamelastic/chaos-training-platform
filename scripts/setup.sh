#!/bin/bash
set -e

echo "🚀 Chaos Engineering Training Platform - Setup"
echo ""

# Check prerequisites
echo "📋 Checking prerequisites..."
command -v python3 >/dev/null 2>&1 || { echo "❌ Python 3.10+ required"; exit 1; }
command -v node >/dev/null 2>&1 || { echo "❌ Node.js 18+ required"; exit 1; }
echo "✅ Prerequisites met"
echo ""

# Backend setup
echo "📦 Setting up backend..."
cd backend

# Create virtual environment if it doesn't exist
if [ ! -d "venv" ]; then
    python3 -m venv venv
    echo "✅ Created virtual environment"
fi

# Activate venv and install dependencies
source venv/bin/activate
pip install --quiet -e .
echo "✅ Backend dependencies installed"
cd ..
echo ""

# Frontend setup
echo "📦 Setting up frontend..."
cd frontend
npm install --silent
echo "✅ Frontend dependencies installed"
cd ..
echo ""

# Create .env if it doesn't exist
if [ ! -f .env ]; then
    cp .env.example .env
    echo "✅ Created .env file"
    echo ""
    echo "⚠️  IMPORTANT: Edit .env and add your EC_API_KEY"
    echo "   Get API key: https://cloud.elastic.co/deployment-features/keys"
    echo ""
    echo "Next steps:"
    echo "  1. Edit .env and add EC_API_KEY"
    echo "  2. Run 'make start' to launch the platform"
    exit 0
fi

echo "✅ Setup complete!"
echo ""
echo "Next steps:"
echo "  Run 'make start' to launch the platform"
echo "  Frontend: http://localhost:3000"
echo "  Backend:  http://localhost:8000"
