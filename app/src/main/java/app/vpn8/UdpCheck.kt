package app.vpn8

import java.io.DataInputStream
import java.net.DatagramPacket
import java.net.DatagramSocket
import java.net.InetAddress
import java.net.InetSocketAddress
import java.net.Socket
import kotlin.random.Random

/** One STUN request through a local SOCKS5 proxy (UDP ASSOCIATE). Diagnostic only. Blocking. */
object UdpCheck {
    fun run(port: Int): String = try {
        val loop = InetAddress.getByName("127.0.0.1")
        Socket().use { tcp ->
            tcp.connect(InetSocketAddress(loop, port), 3000)
            tcp.soTimeout = 5000
            val out = tcp.getOutputStream()
            val inp = DataInputStream(tcp.getInputStream())
            out.write(byteArrayOf(5, 1, 0))
            val hello = ByteArray(2).also { inp.readFully(it) }
            check(hello[1].toInt() == 0) { "SOCKS login refused" }
            out.write(byteArrayOf(5, 3, 0, 1, 0, 0, 0, 0, 0, 0))
            val head = ByteArray(4).also { inp.readFully(it) }
            if (head[1].toInt() != 0) return "FAILED, the helper refuses UDP (code ${head[1]})"
            val addr = ByteArray(if (head[3].toInt() == 4) 16 else 4).also { inp.readFully(it) }
            val relayPort = inp.readUnsignedShort()
            val relay = InetAddress.getByAddress(addr).let { if (it.isAnyLocalAddress) loop else it }

            val host = "stun.cloudflare.com".toByteArray()
            val stun = byteArrayOf(0, 1, 0, 0, 0x21, 0x12, 0xA4.toByte(), 0x42) + Random.nextBytes(12)
            val packet = byteArrayOf(0, 0, 0, 3, host.size.toByte()) + host +
                byteArrayOf((3478 shr 8).toByte(), 3478.toByte()) + stun
            DatagramSocket().use { udp ->
                udp.soTimeout = 3000
                repeat(3) {
                    udp.send(DatagramPacket(packet, packet.size, relay, relayPort))
                    try {
                        udp.receive(DatagramPacket(ByteArray(512), 512))
                        return "OK, UDP passes through the helper"
                    } catch (_: java.net.SocketTimeoutException) {
                    }
                }
            }
            "FAILED, no UDP reply through the helper"
        }
    } catch (e: Exception) {
        "could not run (${e.message})"
    }
}
