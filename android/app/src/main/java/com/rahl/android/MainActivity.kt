package com.rahl.android

import android.os.Build
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)

        setContent {
            MaterialTheme {
                Surface(
                    modifier = Modifier.fillMaxSize(),
                    color = MaterialTheme.colorScheme.background
                ) {
                    RahlDashboard()
                }
            }
        }
    }
}

@Composable
fun RahlDashboard() {
    val device = Build.MODEL ?: "Unknown"
    val androidVersion = Build.VERSION.RELEASE ?: "Unknown"
    val apiLevel = Build.VERSION.SDK_INT

    var selectedTab by remember { mutableStateOf("Dashboard") }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(20.dp)
    ) {
        Text(
            text = "RAHL",
            style = MaterialTheme.typography.displayMedium
        )

        Text(
            text = "Royal Artificial Hyperintelligent Linguist",
            style = MaterialTheme.typography.bodyMedium
        )

        Spacer(modifier = Modifier.height(24.dp))

        Text(
            text = "POWER THROUGH KNOWLEDGE.",
            style = MaterialTheme.typography.labelLarge
        )

        Text(
            text = "CONTROL THROUGH CODE.",
            style = MaterialTheme.typography.labelLarge
        )

        Spacer(modifier = Modifier.height(28.dp))

        Text(
            text = "SYSTEM STATUS",
            style = MaterialTheme.typography.titleLarge
        )

        Card(
            modifier = Modifier
                .fillMaxWidth()
                .padding(vertical = 10.dp)
        ) {
            Column(modifier = Modifier.padding(18.dp)) {
                Text("Android application: INITIALIZED")
                Text("RAHL backend: NOT CONNECTED")
                Text("Security: HTTPS ONLY")
                Text("Application version: 1.0.0")
            }
        }

        Spacer(modifier = Modifier.height(16.dp))

        Text(
            text = "DEVICE DIAGNOSTICS",
            style = MaterialTheme.typography.titleLarge
        )

        Card(
            modifier = Modifier
                .fillMaxWidth()
                .padding(vertical = 10.dp)
        ) {
            Column(modifier = Modifier.padding(18.dp)) {
                Text("Device: $device")
                Text("Android version: $androidVersion")
                Text("API level: $apiLevel")
                Text("Architecture: ${Build.SUPPORTED_ABIS.firstOrNull() ?: "Unknown"}")
            }
        }

        Spacer(modifier = Modifier.height(16.dp))

        Text(
            text = "RAHL MODULES",
            style = MaterialTheme.typography.titleLarge
        )

        listOf(
            "Intelligence" to "Backend integration pending",
            "Voice" to "Not yet configured",
            "Autonomous Agent" to "Not yet connected",
            "Device Diagnostics" to "Local diagnostics available",
            "Security" to "HTTPS-only network policy"
        ).forEach { (name, status) ->
            Card(
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(vertical = 5.dp)
            ) {
                Column(modifier = Modifier.padding(16.dp)) {
                    Text(name, style = MaterialTheme.typography.titleMedium)
                    Text(status, style = MaterialTheme.typography.bodyMedium)
                }
            }
        }

        Spacer(modifier = Modifier.height(20.dp))

        Button(
            onClick = { selectedTab = "Diagnostics refreshed" },
            modifier = Modifier.fillMaxWidth()
        ) {
            Text("REFRESH DIAGNOSTICS")
        }

        Spacer(modifier = Modifier.height(10.dp))

        Text(selectedTab)
    }
}
