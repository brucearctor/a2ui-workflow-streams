{
  description = "A2UI + Temporal Workflow Streams demo";

  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixpkgs-unstable";
    flake-utils.url = "github:numtide/flake-utils";
  };

  outputs = { self, nixpkgs, flake-utils }:
    flake-utils.lib.eachDefaultSystem (system:
      let
        pkgs = nixpkgs.legacyPackages.${system};
      in
      {
        devShells.default = pkgs.mkShell {
          packages = with pkgs; [
            # Python
            python313
            uv

            # Node
            nodejs_22

            # Temporal
            temporal-cli

            # Tunneling (for live demos on phones/tablets)
            cloudflared

            # Tools
            git
            jq
            curl
          ];

          shellHook = ''
            echo "🛒 a2ui-workflow-streams dev shell"
            echo "   python: $(python3 --version)"
            echo "   node:   $(node --version)"
            echo "   uv:     $(uv --version)"
            echo "   cloudflared: $(cloudflared --version 2>&1 | head -1)"
            echo ""
            echo "Run ./scripts/setup.sh to install dependencies"
            echo "Run ./scripts/run-demo.sh to start the demo"
          '';
        };
      });
}
