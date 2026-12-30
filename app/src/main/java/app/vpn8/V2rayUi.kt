package app.vpn8

import android.content.ClipboardManager
import android.content.Context
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.TextButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import com.journeyapps.barcodescanner.ScanContract
import com.journeyapps.barcodescanner.ScanOptions
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

private fun nodeName(link: String) = runCatching { V2Links.parse(link).let { it.name to it.kind } }.getOrNull()

/** The row under the helper chips: what is chosen now; opens the proxy page. */
@Composable
fun V2rayRow(enabled: Boolean, onClick: () -> Unit) {
    val ctx = LocalContext.current
    LaunchedEffect(Unit) { V2Store.load(ctx) }
    val d by V2Store.flow.collectAsState()
    val chosen = if (d.selected.isEmpty()) stringResource(R.string.v2_auto) else nodeName(d.selected)?.first ?: ""
    ActionRow(Ico.GLOBE, stringResource(R.string.v2_row, d.all.size, chosen), enabled = enabled, onClick = onClick)
}

/** Full-screen page: add proxies or subscriptions, then choose automatically or by hand. */
@Composable
fun V2rayPage(onClose: () -> Unit) {
    Dialog(onDismissRequest = onClose, properties = DialogProperties(usePlatformDefaultWidth = false)) {
        BackHandler(onBack = onClose)
        Surface(Modifier.fillMaxSize(), color = MaterialTheme.colorScheme.background) { V2rayList(onClose) }
    }
}

@Composable
private fun V2rayList(onClose: () -> Unit) {
    val ctx = LocalContext.current
    val scope = rememberCoroutineScope()
    LaunchedEffect(Unit) { V2Store.load(ctx) }
    val d by V2Store.flow.collectAsState()
    var input by remember { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }
    var message by remember { mutableStateOf<String?>(null) }
    val nodes = remember(d.manual, d.subs) { d.all.mapNotNull { l -> nodeName(l)?.let { l to it } } }
    val testing by V2Tester.progress.collectAsState()
    var menu by remember { mutableStateOf(false) }
    var askDelete by remember { mutableStateOf(false) }
    val shown = remember(nodes, d.delays, d.sorted) {
        if (d.sorted) nodes.sortedBy { V2Pick.rank(d.delays[it.first]) } else nodes
    }
    val failed = stringResource(R.string.v2_failed)
    val nothing = stringResource(R.string.v2_nothing)

    fun loadSub(url: String) {
        busy = true
        message = null
        scope.launch {
            val r = withContext(Dispatchers.IO) { runCatching { V2Subs.fetch(url) } }
            r.onSuccess { links ->
                V2Store.update(ctx) { s ->
                    val sub = V2Sub(url, links)
                    s.copy(subs = if (s.subs.any { it.url == url }) s.subs.map { if (it.url == url) sub else it } else s.subs + sub)
                }
                input = ""
            }.onFailure { message = "$failed: ${it.message}" }
            busy = false
        }
    }

    fun add(text: String) {
        val t = text.trim()
        if (t.startsWith("http://", true) || t.startsWith("https://", true)) { loadSub(t); return }
        val links = V2Links.extract(t).filter { nodeName(it) != null }
        if (links.isEmpty()) { message = nothing; return }
        message = null
        input = ""
        V2Store.update(ctx) { it.copy(manual = (it.manual + links).distinct()) }
    }

    fun updateAll() {
        val urls = d.subs.map { it.url }
        if (urls.isEmpty()) { message = ctx.getString(R.string.v2_no_subs); return }
        busy = true
        message = null
        scope.launch {
            var ok = 0
            for (url in urls) {
                val links = withContext(Dispatchers.IO) { runCatching { V2Subs.fetch(url) } }.getOrNull() ?: continue
                // A subscription deleted in the meantime stays deleted.
                V2Store.update(ctx) { s -> s.copy(subs = s.subs.map { if (it.url == url) V2Sub(url, links) else it }) }
                ok++
            }
            message = ctx.getString(R.string.v2_updated, ok, urls.size)
            busy = false
        }
    }

    fun paste() {
        val cm = ctx.getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
        cm.primaryClip?.getItemAt(0)?.coerceToText(ctx)?.toString()?.let { add(it) }
    }

    val scanner = rememberLauncherForActivityResult(ScanContract()) { r -> r.contents?.let { add(it) } }

    fun scan() = scanner.launch(
        ScanOptions().setDesiredBarcodeFormats(ScanOptions.QR_CODE).setBeepEnabled(false)
            .setCaptureActivity(PortraitCaptureActivity::class.java).setOrientationLocked(false).setPrompt("")
    )

    fun remove(links: Set<String>) {
        V2Store.remove(ctx, links)
        message = ctx.getString(R.string.v2_removed, links.size)
    }

    fun removeDuplicates() {
        // Same server settings under another name; the one picked by hand is kept.
        val seen = HashSet<String>()
        val order = d.all.sortedByDescending { it == d.selected }
        remove(order.filter { l -> runCatching { !seen.add(V2Links.parse(l).json.toString()) }.getOrDefault(false) }.toSet())
    }

    if (askDelete) AlertDialog(
        onDismissRequest = { askDelete = false },
        text = { Text(stringResource(R.string.v2_remove_all_ask)) },
        confirmButton = {
            TextButton(onClick = {
                askDelete = false
                V2Tester.stop()
                V2Store.update(ctx) { V2Data(sorted = it.sorted) }
            }) { Text(stringResource(R.string.v2_yes)) }
        },
        dismissButton = { TextButton(onClick = { askDelete = false }) { Text(stringResource(R.string.v2_no)) } },
    )

    @Composable
    fun Entry(text: Int, enabled: Boolean = true, onClick: () -> Unit) {
        DropdownMenuItem(text = { Text(stringResource(text)) }, enabled = enabled, onClick = { menu = false; onClick() })
    }

    LazyColumn(
        Modifier.fillMaxSize().safeDrawingPadding().padding(horizontal = 16.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp), contentPadding = PaddingValues(vertical = 12.dp)
    ) {
        item {
            Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    IconBtn(Ico.BACK, onClose)
                    Text(stringResource(R.string.v2_title), Modifier.weight(1f), style = MaterialTheme.typography.titleLarge)
                    Box {
                        IconBtn(Ico.MORE, { menu = true })
                        DropdownMenu(menu, { menu = false }) {
                            Entry(R.string.v2_update_all, !busy) { updateAll() }
                            Entry(R.string.v2_scan, !busy) { scan() }
                            Entry(R.string.v2_paste, !busy) { paste() }
                            if (testing == null) Entry(R.string.v2_test, nodes.isNotEmpty()) { V2Tester.start(ctx) }
                            else Entry(R.string.v2_test_stop) { V2Tester.stop() }
                            DropdownMenuItem(
                                text = { Text(stringResource(R.string.v2_sort)) },
                                trailingIcon = { if (d.sorted) Icon8(Ico.CHECK, MaterialTheme.colorScheme.primary) },
                                onClick = { menu = false; V2Store.update(ctx) { it.copy(sorted = !it.sorted) } },
                            )
                            Entry(R.string.v2_remove_failed, testing == null) { remove(d.delays.filterValues { it < 0 }.keys) }
                            Entry(R.string.v2_remove_dup, testing == null) { removeDuplicates() }
                            Entry(R.string.v2_remove_all) { askDelete = true }
                        }
                    }
                }
                SwitchRow(stringResource(R.string.v2_auto), d.selected.isEmpty()) { auto ->
                    // Off = keep one proxy: the fastest tested one, else the first.
                    V2Store.update(ctx) { s ->
                        s.copy(selected = if (auto) "" else s.all.minByOrNull { V2Pick.rank(s.delays[it]) } ?: "")
                    }
                }
                Hint(stringResource(R.string.v2_auto_hint))
                testing?.let { (done, total) -> Hint(stringResource(R.string.v2_testing, done, total)) }
                TextRow(
                    stringResource(R.string.v2_add), input, "vless:// · vmess:// · https://…",
                    singleLine = false, maxHeight = 140.dp
                ) { input = it }
                TonalPill(Ico.CHECK, stringResource(if (busy) R.string.v2_loading else R.string.v2_add_btn), enabled = !busy && input.isNotBlank()) { add(input) }
                TonalPill(Ico.PASTE, stringResource(R.string.v2_paste), enabled = !busy) { paste() }
                message?.let { Hint(it, error = true) }
            }
        }
        items(d.subs, key = { "sub:" + it.url }) { sub ->
            AppCard {
                Row(Modifier.padding(12.dp), verticalAlignment = Alignment.CenterVertically) {
                    Column(Modifier.weight(1f)) {
                        Text(runCatching { java.net.URI(sub.url).host }.getOrNull() ?: sub.url, maxLines = 1, overflow = TextOverflow.Ellipsis)
                        Hint(stringResource(R.string.v2_sub_count, sub.links.size))
                    }
                    IconBtn(Ico.REFRESH, { loadSub(sub.url) }, enabled = !busy)
                    IconBtn(Ico.TRASH, { V2Store.update(ctx) { s -> s.copy(subs = s.subs - sub) } }, tint = MaterialTheme.colorScheme.error)
                }
            }
        }
        items(shown, key = { it.first }) { (link, info) ->
            val ms = d.delays[link]
            val note = when {
                ms == null -> info.second
                ms < 0 -> info.second + " · " + stringResource(R.string.v2_failed_mark)
                else -> info.second + " · \u2066$ms ms\u2069"
            }
            val delete: (() -> Unit)? = if (link in d.manual) ({ V2Store.remove(ctx, setOf(link)) }) else null
            V2Item(info.first, note, d.selected == link, delete) { V2Store.update(ctx) { it.copy(selected = link) } }
        }
    }
}

@Composable
private fun V2Item(title: String, note: String, selected: Boolean, onDelete: (() -> Unit)?, onPick: () -> Unit) {
    AppCard {
        Row(Modifier.fillMaxWidth().clickable(onClick = onPick).padding(12.dp), verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                Text(title, maxLines = 1, overflow = TextOverflow.Ellipsis)
                Hint(note)
            }
            if (selected) Icon8(Ico.CHECK, MaterialTheme.colorScheme.primary)
            if (onDelete != null) IconBtn(Ico.TRASH, onDelete, tint = MaterialTheme.colorScheme.error)
        }
    }
}
