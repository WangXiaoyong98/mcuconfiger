<!--
 * ****************************************************************************
 *  @file        ProblemsView.vue
 *  @brief       Problems panel: pin conflicts, clock issues and code check
 *
 * ****************************************************************************
 *  @attention
 *  Licensed under the Apache License v. 2 (the "License");
 *  You may not use this file except in compliance with the License.
 *  You may obtain a copy of the License at
 *
 *      https://www.apache.org/licenses/LICENSE-2.0.html
 *
 *  Unless required by applicable law or agreed to in writing, software
 *  distributed under the License is distributed on an "AS IS" BASIS,
 *  WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
 *  See the License for the specific language governing permissions and
 *  limitations under the License.
 *
 * ****************************************************************************
-->

<script setup lang="ts">
import type { Problem } from '~/utils'
import { computed, shallowRef, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'
import { useClockTreeManager, useIpManager, useSummaryManager } from '~/database'
import {
  checkGeneratedCode,
  clockProblems,
  generatorCheck,
  generatorProblems,
  inactivePeripheralProblems,
  pinConflictProblems,
  sortProblems,
  usePinsManager,
  useProjectManager,
  useServerManager,
} from '~/utils'

const emit = defineEmits<{ count: [errors: number, warnings: number] }>()

const { t } = useI18n()
const router = useRouter()
const project = useProjectManager().get()!
const pinsManager = usePinsManager()
const summary = useSummaryManager().get(project.vendor, project.targetChip)
const clock = useClockTreeManager().get(project.vendor, project.targetChip)
const ipManager = useIpManager()
const serverManager = useServerManager()

const checking = shallowRef(false)
const checkFailed = shallowRef(false)

function ownerOf(signal: string) {
  const ip = ipManager.getPeripheral(project.vendor, signal.split(':')[0])
  if (!ip || ip.isPinIp || !ip.signals.value.includes(signal))
    return undefined
  return { instance: ip.instance, activated: ip.activated.value }
}

const problems = computed<Problem[]>(() => {
  void project.configs.revision.value
  const pins = Object.values(pinsManager.pins).map(pin => ({ name: pin.name, function: pin.function.value }))
  return sortProblems([
    ...pinConflictProblems(pinsManager.allocation.value.conflicts, signal => summary?.findPinsBySignals([signal]) ?? []),
    ...inactivePeripheralProblems(pins, ownerOf),
    ...clockProblems(clock?.calculation.value.issues ?? [], node => clock?.nodes[node]?.parameter.value?.display.value || node),
    ...generatorProblems(generatorCheck.value?.errors ?? []),
  ])
})

const errors = computed(() => problems.value.filter(problem => problem.severity === 'error').length)
const warnings = computed(() => problems.value.length - errors.value)
const stale = computed(() => generatorCheck.value !== null && generatorCheck.value.revision !== project.configs.revision.value)

watch([errors, warnings], ([e, w]) => emit('count', e, w), { immediate: true })

async function check() {
  checking.value = true
  checkFailed.value = false
  try {
    await checkGeneratedCode(serverManager.server, project)
  }
  catch (error) {
    checkFailed.value = true
    console.error(t('problems.checkFailed'), error)
  }
  finally {
    checking.value = false
  }
}

function open(problem: Problem) {
  if (router.currentRoute.value.path !== problem.route)
    router.push(problem.route)
}
</script>

<template>
  <div class="problems">
    <div class="problems-toolbar">
      <span class="problems-summary">
        <el-icon class="problem-error"><i class="ri-close-circle-fill" /></el-icon>
        {{ errors }}
        <el-icon class="problem-warning"><i class="ri-error-warning-fill" /></el-icon>
        {{ warnings }}
      </span>
      <el-button size="small" :loading="checking" @click="check">
        <el-icon v-if="!checking">
          <i class="ri-refresh-line" />
        </el-icon>
        <span>{{ $t('problems.check') }}</span>
      </el-button>
      <span v-if="checkFailed" class="problem-error">{{ $t('problems.checkFailed') }}</span>
      <span v-else-if="stale" class="problems-hint">{{ $t('problems.stale') }}</span>
      <span v-else-if="!generatorCheck" class="problems-hint">{{ $t('problems.notChecked') }}</span>
    </div>
    <el-scrollbar class="problems-list">
      <div v-if="!problems.length" class="problems-empty">
        {{ $t('problems.empty') }}
      </div>
      <div
        v-for="(problem, index) in problems"
        :key="`${problem.source}-${problem.target}-${problem.message}-${index}`"
        class="problem-row"
        @click="open(problem)"
      >
        <el-icon :class="`problem-${problem.severity}`">
          <i :class="problem.severity === 'error' ? 'ri-close-circle-fill' : 'ri-error-warning-fill'" />
        </el-icon>
        <el-tag size="small" :type="problem.severity === 'error' ? 'danger' : 'warning'" disable-transitions>
          {{ $t(`problems.sources.${problem.source}`) }}
        </el-tag>
        <span class="problem-target">{{ problem.target }}</span>
        <span class="problem-message">{{ $t(problem.message, problem.params) }}</span>
      </div>
    </el-scrollbar>
  </div>
</template>

<style scoped>
.problems {
  display: flex;
  flex-direction: column;
  height: 100%;
  min-height: 0;
}

.problems-toolbar {
  display: flex;
  align-items: center;
  gap: 12px;
  padding-bottom: 6px;
  font-size: 13px;
}

.problems-summary {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}

.problems-hint {
  color: var(--ep-text-color-secondary);
}

.problems-list {
  flex: 1;
  min-height: 0;
}

.problems-empty {
  color: var(--ep-text-color-secondary);
  padding: 8px 0;
}

.problem-row {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 3px 4px;
  cursor: pointer;
  font-size: 13px;
  border-radius: 4px;
}

.problem-row:hover {
  background-color: var(--ep-fill-color-light);
}

.problem-target {
  font-family: var(--ep-font-family-mono, monospace);
  min-width: 120px;
}

.problem-message {
  flex: 1;
  min-width: 0;
}

.problem-error {
  color: var(--ep-color-danger);
}

.problem-warning {
  color: var(--ep-color-warning);
}
</style>
