// Standalone, read-only server for the public project site. No workbench data.
package main

import (
	"context"
	"crypto/tls"
	"embed"
	"flag"
	"log"
	"net"
	"net/http"
	"net/netip"
	"os"
	"time"

	"github.com/caddyserver/certmagic"
)

// Only these public files can be included in the release binary.
//
//go:embed public/index.html public/site.css public/site.js public/icons.svg public/mark.svg
var assets embed.FS

func serveSite(w http.ResponseWriter, r *http.Request) {
	h := w.Header()
	h.Set("Content-Security-Policy", "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'")
	h.Set("X-Content-Type-Options", "nosniff")
	h.Set("X-Frame-Options", "DENY")
	h.Set("Referrer-Policy", "no-referrer")
	h.Set("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
	h.Set("Cache-Control", "no-cache")
	if r.Method != http.MethodGet && r.Method != http.MethodHead {
		h.Set("Allow", "GET, HEAD")
		http.Error(w, "Method not allowed", http.StatusMethodNotAllowed)
		return
	}
	if r.ContentLength != 0 {
		w.Header().Set("Connection", "close")
		http.Error(w, "No request body expected", http.StatusBadRequest)
		return
	}

	path := r.URL.Path
	switch path {
	case "/", "/index.html":
		path = "/index.html"
		h.Set("Content-Type", "text/html; charset=utf-8")
	case "/site.css":
		h.Set("Content-Type", "text/css; charset=utf-8")
	case "/site.js":
		h.Set("Content-Type", "text/javascript; charset=utf-8")
	case "/icons.svg", "/mark.svg":
		// Reuse the sprite when the graph changes its center.
		h.Set("Cache-Control", "public, max-age=3600")
		h.Set("Content-Type", "image/svg+xml")
	default:
		http.NotFound(w, r)
		return
	}
	file, err := assets.ReadFile("public" + path)
	if err != nil {
		http.NotFound(w, r)
		return
	}
	w.Write(file)
}

func newServer(handler http.Handler) *http.Server {
	return &http.Server{
		Handler:           handler,
		ReadHeaderTimeout: 5 * time.Second,
		ReadTimeout:       8 * time.Second,
		WriteTimeout:      10 * time.Second,
		IdleTimeout:       15 * time.Second,
		MaxHeaderBytes:    16 << 10,
	}
}

func redirectHTTPS(ip string) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Method != http.MethodGet && r.Method != http.MethodHead {
			w.Header().Set("Allow", "GET, HEAD")
			http.Error(w, "Method not allowed", http.StatusMethodNotAllowed)
			return
		}
		// Always redirect to the configured public IP.
		http.Redirect(w, r, "https://"+ip+r.URL.RequestURI(), http.StatusPermanentRedirect)
	})
}

func main() {
	addr := flag.String("listen", "127.0.0.1:4310", "HTTP listen address")
	flag.Parse()
	listener, err := net.Listen("tcp4", *addr)
	if err != nil {
		log.Fatal(err)
	}
	ip := os.Getenv("DEVDOCK_PUBLIC_IP")
	if ip == "" {
		log.Fatal(newServer(http.HandlerFunc(serveSite)).Serve(listener))
	}
	host, err := netip.ParseAddr(ip)
	stateDir := os.Getenv("STATE_DIRECTORY")
	if err != nil || !host.Is4() || !host.IsGlobalUnicast() || host.IsPrivate() || stateDir == "" ||
		os.Getenv("DEVDOCK_AGREE_LE_TOS") != "yes" || *addr != "0.0.0.0:80" {
		log.Fatal("HTTPS requires a public IPv4 address, systemd state directory, HTTP port 80 and acceptance of the Let's Encrypt subscriber agreement")
	}
	// The renewal worker also uses these defaults. Behind OCI's public IP mapping
	// a client without SNI must still receive the certificate for the public IP.
	certmagic.Default.Storage = &certmagic.FileStorage{Path: stateDir}
	certmagic.Default.DefaultServerName = ip
	certmagic.DefaultACME.Agreed = true
	certmagic.DefaultACME.CA = certmagic.LetsEncryptProductionCA
	certmagic.DefaultACME.Profile = "shortlived"
	certmagic.DefaultACME.DisableTLSALPNChallenge = true
	certmagic.DefaultACME.ListenHost = "0.0.0.0"
	manager := certmagic.NewDefault()
	issuer := manager.Issuers[0].(*certmagic.ACMEIssuer)
	handler := redirectHTTPS(ip)
	if os.Getenv("DEVDOCK_HTTP_PREVIEW") == "yes" {
		// Keep the original site reachable until the first external HTTPS check.
		handler = http.HandlerFunc(serveSite)
	}
	plain := newServer(issuer.HTTPChallengeHandler(handler))
	go func() { log.Fatal(plain.Serve(listener)) }()
	if err := manager.ManageAsync(context.Background(), []string{ip}); err != nil {
		log.Fatal(err)
	}
	secure, err := net.Listen("tcp4", "0.0.0.0:443")
	if err != nil {
		log.Fatal(err)
	}
	server := newServer(http.HandlerFunc(serveSite))
	server.TLSConfig = &tls.Config{
		MinVersion:     tls.VersionTLS12,
		GetCertificate: manager.GetCertificate,
	}
	log.Fatal(server.ServeTLS(secure, "", ""))
}
