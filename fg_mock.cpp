#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <string>
#include <unordered_map>
#include <vector>

#include "fg_meta.inc"

static std::unordered_map<uint32_t, uint32_t> fg_mem;
static std::unordered_map<uint32_t, std::string> fg_name;
static std::unordered_map<uint32_t, uint32_t> fg_flags;
static std::unordered_map<std::string, uint32_t> fg_addr;
static std::vector<std::string> fg_errors;
static uint32_t fg_last_read_addr = 0U;
static uint32_t fg_last_read_val = 0U;
static bool fg_has_read = false;

/* Boot */

struct fg_boot {
  fg_boot() {
    for (const auto &r : fg_table) {
      fg_mem[r.addr] = r.reset;
      fg_name[r.addr] = r.name;
      fg_flags[r.addr] = r.flags;
      fg_addr[r.name] = r.addr;
    }
    for (const auto &p : fg_presets) {
      if (fg_addr.count(p.name)) {
        fg_mem[fg_addr[p.name]] = p.value;
      }
    }
  }
};
static fg_boot fg_boot_inst;

/* Clock gate */

static const fg_clock_desc *fg_gate_match(const std::string &name) {
  for (const auto &g : fg_clock_gates) {
    std::string p(g.per);
    if (name.compare(0, p.size(), p) == 0 &&
        (name.size() == p.size() || name[p.size()] == '_')) {
      return &g;
    }
  }
  return nullptr;
}

static void fg_check_gate(uint32_t addr, const std::string &name, bool write) {
  const fg_clock_desc *g = fg_gate_match(name);
  if (g == nullptr || fg_addr.count(g->gate) == 0U) {
    return;
  }
  uint32_t gate_addr = fg_addr[g->gate];
  if ((fg_mem[gate_addr] & (1U << g->bit)) != 0U) {
    return;
  }
  char buf[256];
  std::snprintf(buf, sizeof(buf),
                "%s %s @0x%08X while %s_%s=0",
                write ? "WRITE" : "READ", name.c_str(), addr, g->gate, g->field);
  fg_errors.push_back(buf);
}

/* MMIO */

uint32_t fg_read(uint32_t addr) {
  fg_last_read_addr = addr;
  fg_last_read_val = fg_mem.count(addr) ? fg_mem[addr] : 0U;
  fg_has_read = true;
  if (fg_name.count(addr)) {
    fg_check_gate(addr, fg_name[addr], false);
  }
  return fg_last_read_val;
}

void fg_write(uint32_t addr, uint32_t val) {
  if (fg_name.count(addr) == 0U) {
    char buf[128];
    std::snprintf(buf, sizeof(buf), "WRITE unknown @0x%08X", addr);
    fg_errors.push_back(buf);
    return;
  }
  const std::string &name = fg_name[addr];
  fg_check_gate(addr, name, true);

  if ((fg_flags[addr] & FG_W1C) != 0U && fg_has_read &&
      fg_last_read_addr == addr && val == fg_last_read_val && val != 0U) {
    char buf[256];
    std::snprintf(buf, sizeof(buf),
                  "W1C RMW %s @0x%08X: write-back 0x%08X clears pending bits",
                  name.c_str(), addr, val);
    fg_errors.push_back(buf);
  }
  fg_has_read = false;
  uint32_t prev = fg_mem[addr];
  fg_mem[addr] = ((fg_flags[addr] & FG_W1C) != 0U) ? (prev & ~val) : val;
}

/* Report */

int fg_report(int rc) {
  for (const auto &e : fg_errors) {
    std::printf("[FAIL] %s\n", e.c_str());
  }
  if (fg_errors.empty()) {
    std::printf("[PASS] mmio rules clean\n");
  }
  return (rc != 0 || !fg_errors.empty()) ? 1 : 0;
}
