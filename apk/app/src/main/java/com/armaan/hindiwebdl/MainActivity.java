package com.armaan.hindiwebdl;

import android.app.Activity;
import android.content.Intent;
import android.graphics.Bitmap;
import android.net.Uri;
import android.os.Bundle;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;

public class MainActivity extends Activity {
    private WebView webView;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        webView = new WebView(this);
        setContentView(webView);

        WebSettings s = webView.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setLoadWithOverviewMode(true);
        s.setUseWideViewPort(true);
        s.setMediaPlaybackRequiresUserGesture(false);
        s.setAllowFileAccess(false);

        webView.setWebViewClient(new WebViewClient() {
            @Override
            public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                String url = request.getUrl().toString();
                if (url.startsWith("magnet:") || url.startsWith("torrent:")) {
                    // Try to open in an installed torrent app (qBittorrent/Elementum/Torrest)
                    openMagnet(url);
                    return true;
                }
                // Live host links: let the in-app webview play it (video tag) or
                // fall back to the system browser
                if (url.contains("downloadhub") || url.contains(".mp4") || url.contains(".mkv")) {
                    return false; // in-app
                }
                if (url.startsWith("http") || url.startsWith("https")) {
                    try {
                        startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(url)));
                    } catch (Exception e) { /* no browser */ }
                    return true;
                }
                return false;
            }

            @Override
            public boolean shouldOverrideUrlLoading(WebView view, String url) {
                return shouldOverrideUrlLoading(view, WebResourceRequest.fromUri(Uri.parse(url)));
            }
        });

        // Load the live feed page
        webView.loadUrl("https://armaan83.github.io/kodi-hindi-webdl/");
    }

    private void openMagnet(String magnet) {
        Intent i = new Intent(Intent.ACTION_VIEW, Uri.parse(magnet));
        i.setPackage(null); // any handler
        try {
            startActivity(i);
        } catch (Exception e) {
            // No magnet app installed — show a note
            webView.loadUrl("data:text/html;charset=utf-8," +
                "No torrent app found. Install qBittorrent or Elementum, then tap the magnet again.");
        }
    }

    @Override
    public void onBackPressed() {
        if (webView.canGoBack()) webView.goBack();
        else super.onBackPressed();
    }
}
