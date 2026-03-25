#!/bin/bash
#
# Setup script to install pre-deployment validation checks
#
# Usage: bash setup_deployment_checks.sh
#
# This script:
# 1. Copies the pre-push hook into .git/hooks/
# 2. Makes it executable
# 3. Verifies the setup
#

set -e

echo "🔧 Setting up pre-deployment validation checks..."
echo ""

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
HOOKS_DIR="$REPO_DIR/.git/hooks"
HOOK_FILE="$HOOKS_DIR/pre-push"

# Check if we're in a git repo
if [ ! -d "$REPO_DIR/.git" ]; then
    echo "❌ Error: Not in a git repository"
    exit 1
fi

# Create hooks directory if it doesn't exist
mkdir -p "$HOOKS_DIR"

# Create the pre-push hook
echo "✅ Installing pre-push hook..."
cat > "$HOOK_FILE" << 'EOF'
#!/bin/bash
#
# Pre-push hook: Run validation checks before pushing to remote
#

echo "🔍 Running pre-push validation checks..."
echo ""

# Run validation script
python3 validate_deployment.py

if [ $? -eq 0 ]; then
    echo ""
    echo "✅ All checks passed! Proceeding with push..."
    exit 0
else
    echo ""
    echo "❌ PUSH BLOCKED: Fix validation errors before pushing to production."
    echo ""
    echo "   To bypass (NOT RECOMMENDED): git push --no-verify"
    echo ""
    exit 1
fi
EOF

chmod +x "$HOOK_FILE"
echo "   Pre-push hook installed at: $HOOK_FILE"

# Verify the hook is executable
if [ -x "$HOOK_FILE" ]; then
    echo "✅ Pre-push hook is executable"
else
    echo "❌ Failed to make pre-push hook executable"
    exit 1
fi

# Verify validation script exists
if [ -f "$REPO_DIR/validate_deployment.py" ]; then
    echo "✅ Validation script found at: $REPO_DIR/validate_deployment.py"
else
    echo "❌ Validation script not found!"
    exit 1
fi

# Test run the validation script
echo ""
echo "🧪 Running test validation (this may take a moment)..."
python3 "$REPO_DIR/validate_deployment.py" --imports > /dev/null 2>&1
RESULT=$?

if [ $RESULT -eq 0 ] || [ $RESULT -eq 1 ]; then
    echo "✅ Validation script works correctly"
else
    echo "⚠️  Validation script encountered an issue (exit code: $RESULT)"
fi

echo ""
echo "="*70
echo "✅ SETUP COMPLETE!"
echo "="*70
echo ""
echo "Pre-deployment checks are now enabled!"
echo ""
echo "Next time you run 'git push':"
echo "  • Validation will run automatically"
echo "  • Push will be blocked if errors are found"
echo "  • No bad code will reach production"
echo ""
echo "📖 For more info, see: DEPLOYMENT_CHECKLIST.md"
echo ""
