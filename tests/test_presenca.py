from sexta import presenca as pr

ARP_WIN = """
Interface: 10.0.0.5 --- 0x12
  Internet Address      Physical Address      Type
  10.0.0.1              a4-2b-b0-11-22-33     dynamic
  10.0.0.41             3a-1f-9c-aa-bb-cc     dynamic
  10.0.0.255            ff-ff-ff-ff-ff-ff     static
"""


def test_le_arp_do_windows_e_linux():
    a = pr.parse_arp(ARP_WIN)
    assert a == {"a4:2b:b0:11:22:33": "10.0.0.1", "3a:1f:9c:aa:bb:cc": "10.0.0.41"}
    assert pr.parse_arp("? (10.0.0.7) at 3a:1f:9c:a:b:c [ether] on wlan0") == {"3a:1f:9c:0a:0b:0c": "10.0.0.7"}
    assert pr.norm_mac("3A-1F-9C-AA-BB-CC") == "3a:1f:9c:aa:bb:cc"


def test_saida_so_depois_de_15_min_e_eventos():
    p = pr.Presence()
    names = ["Wender", "Rafaela"]
    assert p.update(names, {"Wender", "Rafaela"}, now=0) == []
    assert p.update(names, {"Wender"}, now=600) == []           # Rafaela com Wi-Fi dormindo: ainda em casa
    ev = p.update(names, {"Wender"}, now=1000)
    assert ev == [{"tipo": "saiu", "pessoa": "Rafaela"}]
    ev = p.update(names, set(), now=2000)
    assert {"tipo": "saiu", "pessoa": "Wender"} in ev and {"tipo": "todos_sairam"} in ev and p.everyone_away
    ev = p.update(names, {"Rafaela"}, now=5000)
    assert ev[0] == {"tipo": "chegou", "pessoa": "Rafaela"} and ev[-1]["tipo"] == "alguem_chegou" and ev[-1]["fora_desde"] == 2000


def test_atalho_do_iphone_e_imediato():
    p = pr.Presence()
    p.update(["Wender"], {"Wender"}, now=0)
    p.set_manual("Wender", "saiu", now=10)
    ev = p.update(["Wender"], set(), now=20)
    assert {"tipo": "todos_sairam"} in ev
