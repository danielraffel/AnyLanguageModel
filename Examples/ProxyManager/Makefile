.PHONY: generate build clean run install help

help: ## Show this help message
	@echo "Proxy Manager - Make Commands"
	@echo ""
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | sort | awk 'BEGIN {FS = ":.*?## "}; {printf "\033[36m%-15s\033[0m %s\n", $$1, $$2}'

generate: ## Generate Xcode project from project.yml
	@echo "🔧 Generating Xcode project..."
	@xcodegen
	@echo "✅ Done! Open with: make open"

build: generate ## Build the app
	@echo "🔨 Building Proxy Manager..."
	@xcodebuild -project ProxyManager.xcodeproj -scheme ProxyManager -configuration Release | xcpretty || xcodebuild -project ProxyManager.xcodeproj -scheme ProxyManager -configuration Release
	@echo "✅ Build complete!"

clean: ## Clean build artifacts
	@echo "🧹 Cleaning..."
	@rm -rf build/
	@rm -rf DerivedData/
	@rm -rf ProxyManager.xcodeproj
	@echo "✅ Clean complete!"

open: generate ## Open project in Xcode
	@open ProxyManager.xcodeproj

run: build ## Build and run the app
	@echo "🚀 Launching Proxy Manager..."
	@open build/Release/ProxyManager.app

install: ## Install dependencies (uv, xcodegen)
	@echo "📦 Installing dependencies..."
	@if ! command -v brew &> /dev/null; then \
		echo "❌ Homebrew not found. Install from https://brew.sh"; \
		exit 1; \
	fi
	@if ! command -v xcodegen &> /dev/null; then \
		echo "Installing XcodeGen..."; \
		brew install xcodegen; \
	else \
		echo "✅ XcodeGen already installed"; \
	fi
	@if ! command -v uv &> /dev/null; then \
		echo "Installing uv..."; \
		curl -LsSf https://astral.sh/uv/install.sh | sh; \
	else \
		echo "✅ uv already installed"; \
	fi
	@echo "✅ Dependencies ready!"

logs: ## Show proxy logs
	@if [ -f ~/.proxy-manager/logs/proxy.log ]; then \
		tail -f ~/.proxy-manager/logs/proxy.log; \
	else \
		echo "No logs found. Start the app first."; \
	fi

test-proxy: ## Test the proxy manually
	@echo "🧪 Testing proxy..."
	@cd ~/ai-gateway/proxy && uv run python -m src.proxy_server
